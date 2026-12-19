"""R5 offline tests: real shop URL, composition, acknowledgement and HTML code.
Only persistence, provider transport and framework response are substituted.
"""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from urllib.parse import quote, urlsplit
from html import escape
import logging
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]


def load(path, names, ns):
    file = ROOT / path
    nodes = []
    for node in ast.parse(file.read_text(encoding="utf-8")).body:
        name = getattr(node, "name", None)
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        if name in names:
            nodes.append(node)
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(file), "exec"), ns)


class KickChatRejected(Exception):
    def __init__(self, status):
        self.status = status


class ShopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.origin = "https://streamvolt.dpdns.org"
        self.url = self.origin + "/api/shop/my-streamer"
        self.settings = NS(DASHBOARD_PUBLIC_URL=self.origin, COMMUNITY_REGISTRATION_ORIGIN=None)
        self.items = Mock(return_value=[NS(name="Reward", price=20)])
        self.ns = dict(quote=quote, urlsplit=urlsplit, re=re,
                       KickChatRejected=KickChatRejected, get_shop_items=self.items,
                       logging=logging, logger=logging.getLogger(__name__))
        load("backend/app/services/public_shop.py", {"_https_origin", "public_shop_url"}, self.ns)
        load("backend/app/services/builtin_chat_commands.py", {"TOKEN", "render_builtin_response"}, self.ns)
        load("backend/app/services/shop_chat_reply.py", {"FALLBACK", "fits", "compose_shop_reply", "delivery_ack", "send_shop_reply"}, self.ns)

    def compose(self, response=""):
        return self.ns["compose_shop_reply"](None, NS(id=7, slug="my-streamer"),
                                             self.settings, {"name": "!shop", "response": response}, "viewer", "")

    def test_default_without_discord_registration_origin(self):
        self.assertEqual(self.compose(), (self.url, self.url))
        self.items.assert_not_called()

    def test_prefer_current_dashboard_over_old_origin(self):
        self.settings.COMMUNITY_REGISTRATION_ORIGIN = "https://old.example.test"
        self.assertEqual(self.compose("{shop_url}"), (self.url, self.url))

    def test_legacy_direct_backend_origin(self):
        self.settings.DASHBOARD_PUBLIC_URL = "http://localhost:5173"
        self.settings.COMMUNITY_REGISTRATION_ORIGIN = "https://legacy.example.test/"
        result = "https://legacy.example.test/shop/my-streamer"
        self.assertEqual(self.compose(), (result, result))

    def test_invalid_origins_keep_listing(self):
        for raw in ("", "http://example.test", "https://u:p@example.test", "https://example.test/path",
                    "https://example.test?x=1", "https://example.test#foo", "https://example.test:bogus"):
            self.settings.DASHBOARD_PUBLIC_URL = raw
            self.assertEqual(self.compose(), ("Community shop: Reward: 20 points", None))

    def test_custom_template_and_links(self):
        self.assertEqual(self.compose("Rewards: {shop_url}"), ("Rewards: " + self.url, self.url))
        text, link = self.compose("Rewards: {items}")
        self.assertEqual(text, "Rewards: Reward: 20 points | " + self.url)
        self.assertEqual(link, self.url)
        self.items.assert_called_with(None, 7)
        self.assertEqual(self.compose("{response} " + "x"*440), (self.url, self.url))

    async def test_deliver_canonical_url_once(self):
        send = AsyncMock(return_value={"data": {"is_sent": True}})
        text, link = self.compose()
        await self.ns["send_shop_reply"](send, None, 7, 100, text, link)
        send.assert_awaited_once_with(db=None, broadcaster_user_id=100, message=self.url)

    async def test_provider_rejects_link_no_bypass(self):
        send = AsyncMock(side_effect=[KickChatRejected(400), {"data": {"is_sent": True}}])
        text, link = self.compose()
        await self.ns["send_shop_reply"](send, None, 7, 100, text, link)
        self.assertEqual(send.await_count, 2)
        self.assertEqual(send.await_args.kwargs["message"], self.ns["FALLBACK"])
        self.assertNotIn(self.url, send.await_args.kwargs["message"])

    async def test_unknown_ack_never_retry(self):
        send = AsyncMock(return_value={})
        await self.ns["send_shop_reply"](send, None, 7, 100, *self.compose())
        send.assert_awaited_once()

    def test_existing_catalog_html_and_copy(self):
        ns = dict(escape=escape, token_urlsafe=lambda _: "testnonce", HTMLResponse=lambda html, **kw: NS(html=html, **kw),
                  period_label=lambda period: period)
        load("backend/app/api/public_shop.py", {"shop_page"}, ns)
        item = dict(name="<Reward>", description="safe", price=20, inventory=None,
                    per_user_limit=None, global_purchase_limit=None, command='!buy "Reward"', available=True)
        response = ns["shop_page"]("My streamer", [item])
        self.assertEqual(response.status_code, 200)
        self.assertIn("&lt;Reward&gt;", response.html)
        self.assertIn('value="!buy &quot;Reward&quot;"', response.html)
        self.assertIn("Copy command", response.html)
        self.assertIn("navigator.clipboard.writeText(i.value)", response.html)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertIn("nonce-testnonce", response.headers["Content-Security-Policy"])
        # Existing server route is exactly the stripped /api/ path; no login page.
        self.assertIn("@router.get('/shop/{slug}'", (ROOT/"backend/app/api/public_shop.py").read_text())
        nginx = (ROOT/"deployment/nginx.conf").read_text()
        self.assertIn("location /api/", nginx)
        self.assertIn("proxy_pass http://api:8000/;", nginx)


if __name__ == "__main__":
    unittest.main(verbosity=2)
