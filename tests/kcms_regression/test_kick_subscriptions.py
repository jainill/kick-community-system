"""Offline HTTP contract and route guard checks; never contacts Kick or a database."""
import ast
import asyncio
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.app.services import kick_subscription_service as svc


def row(rid="sub-1", **changes):
    return dict({"id": rid, "app_id": "our-app", "broadcaster_user_id": 123,
                 "event": svc.EVENT, "version": 1, "method": "webhook"}, **changes)


class Provider:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls = []
        self.user = 123
        self.post_error = False
        self.delay = False
        self.fail = None

    def handle(self, request):
        assert request.headers["Authorization"] == "Bearer fake-token"
        assert request.url.host == "api.kick.com"
        self.calls.append(request)
        if self.fail == request.method:
            return httpx.Response(429, json={"message": "DO NOT LEAK fake-token"})
        if request.url.path == "/public/v1/users":
            return httpx.Response(200, json={"data": [{"user_id": self.user}]})
        assert request.url.path == "/public/v1/events/subscriptions"
        if request.method == "GET":
            assert request.url.params["broadcaster_user_id"] == "123"
            return httpx.Response(200, json={"data": self.rows})
        if request.method == "POST":
            assert json.loads(request.content) == {
                "events": [{"name": svc.EVENT, "version": 1}], "method": "webhook"}
            if self.post_error:
                return httpx.Response(200, json={"data": [
                    {"name": svc.EVENT, "version": 1, "error": "DO NOT LEAK fake-token"}]})
            if not self.delay:
                self.rows.append(row())
            return httpx.Response(200, json={"data": [
                {"name": svc.EVENT, "version": 1, "subscription_id": "sub-1"}]})
        if request.method == "DELETE":
            ids = request.url.params.get_list("id")
            assert ids
            self.rows = [r for r in self.rows if r["id"] not in ids]
            return httpx.Response(204)
        raise AssertionError("Unexpected method")

    def mutations(self):
        return [r for r in self.calls if r.method in ("POST", "DELETE")]


class SubscriptionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        svc._recent_create.clear()

    async def exercise(self, provider, action):
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider.handle)) as client:
            api = svc.KickSubscriptions(client, "fake-token", "our-app", "123")
            return await getattr(api, action)()

    async def test_create_verified_and_second_repair_no_duplicate(self):
        p = Provider()
        self.assertEqual((await self.exercise(p, "ensure"))["state"], "subscribed")
        self.assertEqual((await self.exercise(p, "ensure"))["count"], 1)
        self.assertEqual([m.method for m in p.mutations()], ["POST"])

    async def test_status_is_read_only(self):
        p = Provider()
        self.assertEqual((await self.exercise(p, "status"))["state"], "missing")
        self.assertEqual(len(p.calls), 1)
        self.assertFalse(p.mutations())

    async def test_repair_deduplicates_only_exact_scope(self):
        unrelated = [row("foreign-channel", broadcaster_user_id=999),
                     row("foreign-app", app_id="foreign-app"),
                     row("different-version", version=2),
                     row("different-method", method="other"),
                     row("different-event", event="channel.followed")]
        p = Provider([row("a"), row("b"), row("c"), *unrelated])
        self.assertEqual((await self.exercise(p, "ensure"))["state"], "subscribed")
        self.assertEqual(p.mutations()[0].url.params.get_list("id"), ["b", "c"])
        self.assertEqual(p.rows, [row("a"), *unrelated])

    async def test_cleanup_exact_scope_and_no_content(self):
        p = Provider([row("a"), row("b"), row("other", broadcaster_user_id=456),
                      row("follow", event="channel.followed")])
        self.assertEqual((await self.exercise(p, "cleanup"))["state"], "removed")
        self.assertEqual(p.mutations()[0].url.params.get_list("id"), ["a", "b"])
        self.assertEqual(len(p.rows), 2)

    async def test_empty_cleanup_is_noop(self):
        p = Provider()
        self.assertEqual((await self.exercise(p, "cleanup"))["state"], "removed")
        self.assertFalse(p.mutations())

    async def test_mismatched_token_refuses_mutation(self):
        for action in ("ensure", "cleanup"):
            p = Provider([row()])
            p.user = 456
            with self.assertRaises(svc.SubscriptionError):
                await self.exercise(p, action)
            self.assertFalse(p.mutations())

    async def test_foreign_app_ambiguous_refuses_mutation(self):
        p = Provider([row(app_id="foreign")])
        with self.assertRaises(svc.SubscriptionError):
            await self.exercise(p, "ensure")
        self.assertFalse(p.mutations())

    async def test_malformed_metadata_refuses_mutation(self):
        for malformed in ({}, row(version=True), row(broadcaster_user_id="123"),
                          row(id=""), row(app_id=None)):
            p = Provider([malformed])
            with self.assertRaises(svc.SubscriptionError):
                await self.exercise(p, "ensure")
            self.assertFalse(p.mutations())

    async def test_conflicting_id_refuses_cleanup(self):
        p = Provider([row("a"), row("a", broadcaster_user_id=456)])
        with self.assertRaises(svc.SubscriptionError):
            await self.exercise(p, "cleanup")
        self.assertFalse(p.mutations())

    async def test_http_status_error_is_sanitized(self):
        p = Provider()
        p.fail = "GET"
        with self.assertRaises(svc.SubscriptionError) as ctx:
            await self.exercise(p, "ensure")
        self.assertIn("429", str(ctx.exception))
        self.assertNotIn("fake-token", str(ctx.exception))
        self.assertFalse(p.mutations())

    async def test_per_event_error_no_false_success(self):
        p = Provider()
        p.post_error = True
        with self.assertRaises(svc.SubscriptionError) as ctx:
            await self.exercise(p, "ensure")
        self.assertNotIn("fake-token", str(ctx.exception))
        self.assertEqual((await self.exercise(p, "ensure"))["state"], "unknown")
        self.assertEqual(len(p.mutations()), 1)

    async def test_delayed_listing_no_blind_retry_or_false_cleanup(self):
        p = Provider()
        p.delay = True
        self.assertEqual((await self.exercise(p, "ensure"))["state"], "unknown")
        self.assertEqual((await self.exercise(p, "ensure"))["state"], "unknown")
        with self.assertRaises(svc.SubscriptionError):
            await self.exercise(p, "cleanup")
        self.assertEqual(len(p.mutations()), 1)

    async def test_wrong_scope_or_local_mapping_before_http(self):
        for creds in ({"kick_user_id": "123", "scopes": ["chat:write"]},
                      {"kick_user_id": "456", "scopes": ["events:subscribe"]}):
            with patch.object(svc.httpx, "AsyncClient") as client:
                with self.assertRaises(svc.SubscriptionError):
                    await svc.manage_subscription(creds, "our-app", "123", "repair")
                client.assert_not_called()

    async def test_invalid_channel_identity(self):
        for value in (True, "001", "-1", "abc", 0, 2**63, None, "１２３"):
            with self.assertRaises(svc.SubscriptionError):
                svc.channel_number(value)


class RouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = (ROOT / "backend/app/api/kick_integration.py").read_text()
        self.tree = ast.parse(self.source)
        self.nodes = {n.name: n for n in self.tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def test_owner_only_routes_no_client_channel_ids(self):
        for name, path in (("webhook_status", "/webhook-status"), ("webhook_repair", "/webhook-repair"),
                           ("disconnect", "/disconnect")):
            node = self.nodes[name]
            self.assertEqual([a.arg for a in node.args.args], ["account", "db"])
            self.assertIn("Depends(require_owner)", ast.unparse(node.args))
            self.assertIn(path, ast.unparse(node.decorator_list[0]))
            self.assertIn("subscription_lock(account.streamer_id)", ast.unparse(node))

    async def test_tenant_mapping_guard_prevents_provider_call(self):
        class Column:
            def __eq__(self, other): return True
            def is_(self, other): return True
        streamer_model = SimpleNamespace(id=Column(), is_active=Column())
        connection_model = SimpleNamespace(streamer_id=Column(), is_connected=Column())
        class Query:
            def __init__(self, row): self.row = row
            def filter(self, *a): return self
            def populate_existing(self): return self
            def first(self): return self.row
        db = SimpleNamespace(query=lambda model: Query(
            SimpleNamespace(kick_channel_id="456") if model is streamer_model else
            SimpleNamespace(kick_user_id="123")))
        provider = AsyncMock()
        ns = dict(Streamer=streamer_model, KickConnection=connection_model,
                  get_valid_kick_credentials=AsyncMock(return_value={"streamer_id": 1, "kick_user_id": "123"}),
                  manage_subscription=provider, result=svc.result, SubscriptionError=svc.SubscriptionError)
        exec(compile(ast.Module(body=[self.nodes["subscription_operation"]], type_ignores=[]), "<route>", "exec"), ns)
        outcome = await ns["subscription_operation"](db, 1, "repair")
        self.assertEqual(outcome["state"], "unknown")
        provider.assert_not_awaited()

    async def test_disconnect_warning_and_local_clear_even_on_remote_failure(self):
        # Execute the actual handler body with isolated fake DB and dependencies.
        class Column:
            def __eq__(self, other): return True
        streamer = SimpleNamespace(kick_channel_id="123")
        class Query:
            def filter(self, *a): return self
            def populate_existing(self): return self
            def with_for_update(self): return self
            def first(self): return streamer
        account = SimpleNamespace(streamer_id=7, role="owner")
        calls = []
        class DB:
            def query(self, model): return Query()
            def commit(self): calls.append("commit")
            def rollback(self): calls.append("rollback")
        async def cleanup(db, streamer_id, operation):
            self.assertEqual((streamer_id, operation), (7, "cleanup"))
            self.assertEqual(streamer.kick_channel_id, "123")
            calls.append("cleanup")
            return svc.result("unknown", "Unavailable", None)
        def disconnect_local(db, streamer_id):
            self.assertIsNone(streamer.kick_channel_id)
            self.assertEqual(streamer_id, 7)
            calls.append("local")
            return True
        def audit(db, **kwargs):
            self.assertEqual(kwargs["after_data"]["webhook_cleanup"], "unknown")
            calls.append("audit")
        node = self.nodes["disconnect"]
        node.decorator_list = []
        ns = dict(DashboardAccount=object, Session=object, Depends=lambda x: None,
                  require_owner=None, get_db=None, Streamer=SimpleNamespace(id=Column()),
                  subscription_lock=lambda _: asyncio.Lock(), subscription_operation=cleanup,
                  disconnect_kick_connection=disconnect_local, record_audit_log=audit)
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<disconnect>", "exec"), ns)
        response = await ns["disconnect"](account, DB())
        self.assertTrue(response["success"])
        self.assertTrue(response["warning"])
        self.assertEqual(calls, ["cleanup", "local", "audit", "commit"])

    def test_callback_after_commit_and_cleanup_before_token_clear(self):
        body = ast.unparse(self.nodes["callback"])
        self.assertLess(body.index("db.commit()"), body.index('subscription_operation'))
        disconnect = ast.unparse(self.nodes["disconnect"])
        self.assertLess(disconnect.index("subscription_operation"), disconnect.index("disconnect_kick_connection"))
        self.assertIn("webhook_cleanup", disconnect)
        self.assertIn("warning", disconnect)

    def test_ui_owner_gate_and_manual_repair(self):
        panel = (ROOT / "dashboard/src/components/KickConnectionPanel.tsx").read_text()
        self.assertIn("status?.can_manage && status.connected", panel)
        self.assertIn("/kick/integration/webhook-repair", panel)
        self.assertIn("/kick/integration/webhook-status", panel)
        self.assertIn("uiConfirm(", panel)
        self.assertNotIn("setInterval", panel)
        self.assertNotIn("access_token", panel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
