"""Controller and authenticated route tests; synthetic subprocesses, no provider calls."""
import ast
from contextlib import nullcontext
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
from unittest import TestCase, main, skipUnless
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.app.services import service_controller as c


class StateTests(TestCase):
    def setUp(self):
        self.state = c.initial_state()
        self.state["heartbeat"] = time.time()
        self.audit = Mock()
        self.read = patch.object(c, "read_state", side_effect=lambda: copy.deepcopy(self.state))
        self.write = patch.object(c, "write_state", side_effect=self.save)
        self.lock = patch.object(c, "lock", side_effect=lambda *a: nullcontext())
        for p in (self.read, self.write, self.lock):
            p.start()
            self.addCleanup(p.stop)

    def save(self, state):
        self.state = copy.deepcopy(state)

    def submit(self, action="restart", target="backend"):
        return c.submit(action, target, 1, self.audit)

    def test_allowlist_and_audit_before_queue(self):
        for action, target in (("stop", "backend"), ("stop", "all"), ("start", "tunnel"),
                               ("restart", "controller"), ("restart", "backend;whoami"),
                               ("exec", "all")):
            with self.assertRaises(c.ControllerError):
                self.submit(action, target)
        self.audit.assert_not_called()
        self.audit.side_effect = lambda job: self.assertIsNone(self.state["job"])
        job = self.submit()
        self.assertEqual(self.state["job"], job)
        self.assertEqual(job["status"], "queued")
        self.assertNotIn("password", json.dumps(self.state))
        with self.assertRaises(c.ControllerError):
            self.submit("restart", "nginx")
        self.audit.assert_called_once()

    def test_failed_audit_does_not_publish(self):
        self.audit.side_effect = RuntimeError("audit unavailable")
        with self.assertRaises(RuntimeError):
            self.submit()
        self.assertIsNone(self.state["job"])

    def test_stale_or_recovery_busy_no_queue(self):
        self.state["heartbeat"] -= c.STALE_SECONDS + 1
        with self.assertRaises(c.ControllerError):
            self.submit()
        self.state["heartbeat"] = time.time()
        self.state["snapshot"]["recovering"] = True
        with self.assertRaises(c.ControllerError):
            self.submit()
        self.audit.assert_not_called()

    def test_discord_hold_persisted_before_stop_and_survives_failure(self):
        self.submit("stop", "discord")
        self.assertFalse(c.process_job())  # Give the HTTP response time to return.
        self.state["job"]["created"] -= 5
        def stopped(action, target, desired):
            self.assertFalse(self.state["discord_desired"])
            self.assertFalse(desired)
            self.assertEqual((action, target), ("stop", "discord"))
            return False, "synthetic failure"
        with patch.object(c, "execute", side_effect=stopped):
            self.assertTrue(c.process_job())
        self.assertIsNone(self.state["job"])
        self.assertEqual(self.state["history"][0]["status"], "failed")
        with self.assertRaises(c.ControllerError):
            self.submit("restart", "discord")
        self.submit("start", "discord")
        self.state["job"]["created"] -= 5
        with patch.object(c, "execute", return_value=(True, "synthetic success")) as execute:
            self.assertTrue(c.process_job())
        self.assertTrue(self.state["discord_desired"])
        execute.assert_called_once_with("start", "discord", True)

    def test_recovery_respects_hold_and_no_unhealthy_running_restart(self):
        self.state["discord_desired"] = False
        states = {k: {"state": "RUNNING"} for k in c.NAMES}
        states["discord"]["state"] = "STOPPED"
        with patch.object(c, "service_status", return_value=states), patch.object(c, "execute") as run:
            c.reconcile()
            run.assert_not_called()
            states["nginx"]["state"] = "EXITED"
            run.return_value = (True, "recovered")
            c.reconcile()
            run.assert_called_once_with("recover", "all", False)
            states["nginx"]["state"] = "RUNNING"
            states["discord"]["state"] = "RUNNING"
            run.reset_mock()
            c.reconcile()
            run.assert_called_once_with("stop", "discord", False)

    def test_history_bound_and_interrupted(self):
        for _ in range(c.HISTORY_LIMIT + 5):
            self.state["job"] = {"id":"test", "status":"running"}
            c.finish(self.state,"interrupted","not replayed")
        self.assertEqual(len(self.state["history"]),c.HISTORY_LIMIT)
        self.assertIsNone(self.state["job"])
        self.assertEqual(self.state["history"][0]["status"],"interrupted")


class ExecutionTests(TestCase):
    def states(self, **changes):
        return {k: {"state": changes.get(k, "RUNNING")} for k in c.NAMES}

    def test_restart_all_order_and_hold(self):
        with patch.object(c,"preflight",return_value=True), patch.object(c,"service_status",return_value=self.states(discord="STOPPED")), patch.object(c,"control",return_value=True) as control, patch.object(c,"wait_ready",return_value=True), patch.object(c,"public_ready_url",return_value="https://example.test/api/ready"):
            self.assertTrue(c.execute("restart","all",False)[0])
            self.assertEqual([call.args for call in control.call_args_list],[("restart","backend"),("restart","nginx"),("restart","tunnel")])

    def test_invalid_or_failed_preflight_no_service_change(self):
        with patch.object(c,"control") as control, patch.object(c,"preflight",return_value=False):
            self.assertFalse(c.execute("stop","backend",True)[0])
            self.assertFalse(c.execute("restart","backend",True)[0])
            control.assert_not_called()

    def test_restart_returns_failure_when_readiness_fails(self):
        with patch.object(c,"preflight",return_value=True), patch.object(c,"service_status",return_value=self.states()), patch.object(c,"control",return_value=True), patch.object(c,"wait_ready",return_value=False):
            self.assertFalse(c.execute("restart","backend",True)[0])

    def test_control_rejects_arbitrary_args_and_output_is_sanitized(self):
        with patch.object(c,"run",return_value=SimpleNamespace(returncode=0,stdout="secret")) as run:
            with self.assertRaises(c.ControllerError):
                c.control("stop;ls","backend")
            with self.assertRaises(c.ControllerError):
                c.control("restart","../../tmp")
            self.assertTrue(c.control("restart","nginx"))
            run.assert_called_once_with([c.SUPERVISOR,"restart","streamvolt-nginx"],80)
        with patch.object(c,"run",return_value=SimpleNamespace(returncode=3,stdout="streamvolt-nginx RUNNING pid 48, uptime 1 day, 0:01:02\nstreamvolt-discord STOPPED private data\nother RUNNING pid 2, uptime 0:01:00")):
            status=c.service_status()
            self.assertEqual(status["nginx"]["pid"],48)
            self.assertEqual(status["discord"]["state"],"STOPPED")
            self.assertNotIn("private data",json.dumps(status))
            self.assertEqual(status["backend"]["state"],"UNKNOWN")

    @skipUnless(os.name=="posix","Real Unix file locking only on Linux")
    def test_private_atomic_storage(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(c,"DIRECTORY",Path(directory)/"control"):
            c.initialize()
            self.assertFalse(c.snapshot()["available"])
            with c.lock():
                state=c.read_state()
                state["discord_desired"]=False
                c.write_state(state)
            c.initialize()
            self.assertFalse(c.snapshot()["discord_desired"])
            path=c.DIRECTORY/"state.json"
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            path.chmod(0o644)
            with self.assertRaises(c.ControllerError):
                c.snapshot()


class RouteTests(TestCase):
    def test_actual_route_auth_and_confirmation(self):
        from fastapi import APIRouter, Depends, FastAPI, HTTPException, Response, Header
        from fastapi.testclient import TestClient
        from pydantic import BaseModel, Field, ConfigDict
        from typing import Literal
        class ConfirmAction(BaseModel):
            password: str = Field(min_length=1,max_length=256)
        def auth(x_test_owner: str = Header(default="")):
            if x_test_owner != "owner":
                raise HTTPException(403,"Platform authentication required")
            return SimpleNamespace(id=9)
        db=Mock()
        audit=Mock()
        def reauth(db_,owner,payload):
            if payload.password!="test":
                raise HTTPException(403,"Wrong password")
        settings=SimpleNamespace(APP_ENV="production",SERVICE_MANAGEMENT_ENABLED=True)
        namespace=dict(APIRouter=APIRouter,Depends=Depends,HTTPException=HTTPException,
                       Response=Response,Session=object,PlatformAccount=object,Literal=Literal,
                       ConfigDict=ConfigDict,ConfirmAction=ConfirmAction,
                       get_settings=lambda:settings,get_db=lambda:db,
                       get_current_platform_account=auth,reauthenticate=reauth,
                       private=lambda response:response.headers.__setitem__("Cache-Control","no-store"),
                       record_audit_log=audit,controller=c)
        source=ROOT/"backend/app/api/service_management.py"
        tree=ast.parse(source.read_text())
        tree.body=[n for n in tree.body if not isinstance(n,(ast.Import,ast.ImportFrom))]
        exec(compile(tree,str(source),"exec"),namespace)
        app=FastAPI()
        app.include_router(namespace["router"])
        client=TestClient(app)
        root="/platform/control/services"
        headers={"x-test-owner":"owner"}
        with patch.object(c,"snapshot",return_value={"available":True}), patch.object(c,"submit") as submit:
            def accepted(action,target,actor,audit_request):
                job={"id":"abc","action":action,"target":target}
                audit_request(job)
                return job
            submit.side_effect=accepted
            self.assertEqual(client.get(root).status_code,403)
            self.assertEqual(client.post(root+"/jobs",json={"action":"restart","target":"backend","password":"test"}).status_code,403)
            result=client.get(root,headers=headers)
            self.assertEqual(result.headers["cache-control"],"no-store")
            self.assertEqual(client.post(root+"/jobs",headers=headers,json={"action":"stop","target":"backend","password":"test"}).status_code,400)
            self.assertEqual(client.post(root+"/jobs",headers=headers,json={"action":"restart","target":"backend","password":"wrong"}).status_code,403)
            self.assertEqual(client.post(root+"/jobs",headers=headers,json={"action":"restart","target":"backend","password":"test","command":"ls"}).status_code,422)
            submit.assert_not_called()
            result=client.post(root+"/jobs",headers=headers,json={"action":"restart","target":"backend","password":"test"})
            self.assertEqual(result.status_code,202)
            self.assertEqual(result.json()["id"],"abc")
            self.assertEqual(audit.call_args.kwargs["actor_platform_account_id"],9)
            self.assertEqual(audit.call_args.kwargs["target_id"],"abc")
            self.assertNotIn("password",str(audit.call_args))
            db.commit.assert_called_once()
            settings.SERVICE_MANAGEMENT_ENABLED=False
            self.assertFalse(client.get(root,headers=headers).json()["available"])
            self.assertEqual(client.post(root+"/jobs",headers=headers,json={"action":"restart","target":"backend","password":"test"}).status_code,503)

    def test_activation_script_persistence_contract(self):
        s=(ROOT/"deployment/activate-service-controller.sh").read_text()
        self.assertIn("autostart=false",s)
        self.assertIn("for SERVICE in streamvolt-controller; do",s)
        self.assertIn("trap 'status=$?",s)
        self.assertNotIn("alembic upgrade",s)
        self.assertNotIn("pip install",s)
        self.assertNotIn("git pull",s)


if __name__ == "__main__":
    main(verbosity=2)
