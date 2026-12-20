import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from cryptography.fernet import Fernet
from pydantic import SecretStr
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.services.owner_security import encrypt_connection_ip, reveal_ip, cutoff
from backend.app.models.dashboard_session import DashboardSession
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.streamer import Streamer
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.audit_log import AuditLog
from backend.app.models.user import User
from backend.app.models.kick_connection import KickConnection
from unittest.mock import patch

class OwnerControlTests(unittest.TestCase):
    def test_encryption_and_no_spoofed_header(self):
        settings=SimpleNamespace(OWNER_LOGIN_IP_ENABLED=True, OWNER_LOGIN_IP_KEY=SecretStr(Fernet.generate_key().decode()))
        req=SimpleNamespace(client=SimpleNamespace(host="203.0.113.42"), headers={"x-forwarded-for":"198.51.100.1"})
        enc=encrypt_connection_ip(req,settings)
        self.assertNotIn("203.0.113.42",enc)
        self.assertEqual(reveal_ip(enc,settings),"203.0.113.42")
        settings.OWNER_LOGIN_IP_ENABLED=False
        self.assertIsNone(encrypt_connection_ip(req,settings)); self.assertIsNone(reveal_ip(enc,settings))
    def test_invalid_address_and_key(self):
        settings=SimpleNamespace(OWNER_LOGIN_IP_ENABLED=True, OWNER_LOGIN_IP_KEY=SecretStr("invalid"))
        self.assertIsNone(encrypt_connection_ip(SimpleNamespace(client=SimpleNamespace(host="invalid")),settings))
    def test_retention(self):
        self.assertAlmostEqual((datetime.now(timezone.utc)-cutoff()).total_seconds(),30*86400,delta=1)
    def test_additive_migration(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from sqlalchemy import inspect
        module=import_module("backend.alembic.versions.a36c01f2b390_owner_security_events")
        engine=create_engine("sqlite://")
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                module.upgrade()
                self.assertIn("owner_security_events",inspect(conn).get_table_names())
                module.downgrade()
                self.assertNotIn("owner_security_events",inspect(conn).get_table_names())
        engine.dispose()
    def test_private_table(self):
        self.assertEqual(set(OwnerSecurityEvent.__table__.columns.keys()),{"id","scope","streamer_id","account_id","successful","encrypted_ip","created_at"})
    def test_route_contract(self):
        source=(Path(__file__).resolve().parents[2]/"backend/app/api/owner_control.py").read_text()
        self.assertEqual(source.count("@router."),source.count("Depends(get_current_platform_account)"))
        self.assertNotIn("session_token_hash",source)
        self.assertIn('"no-store"',source)
        self.assertIn('confirm(owner,payload)',source)
    def test_login_records(self):
        from backend.app.services.owner_security import record_login
        engine=create_engine("sqlite://")
        # record_login locks the parent tenant to prevent writes after deletion.
        # The fixture must contain the real parent table and existing tenant.
        Streamer.__table__.create(engine)
        OwnerSecurityEvent.__table__.create(engine)
        with Session(engine) as db:
            db.add(Streamer(id=1,name="Test Tenant",slug="test-tenant"))
            db.add(OwnerSecurityEvent(scope="platform",successful=True,created_at=datetime.now(timezone.utc)-timedelta(days=31)))
            db.commit()
            settings=SimpleNamespace(OWNER_LOGIN_IP_ENABLED=False,OWNER_LOGIN_IP_KEY=None)
            with patch("backend.app.services.owner_security.get_settings",return_value=settings):
                record_login(db,SimpleNamespace(client=None),"streamer",False,1,2)
            row=db.query(OwnerSecurityEvent).one(); self.assertFalse(row.successful); self.assertEqual(row.account_id,2); self.assertIsNone(row.encrypted_ip)
            self.assertEqual(row.streamer_id,1)
        engine.dispose()

    def test_login_records_do_not_recreate_deleted_tenant(self):
        from backend.app.services.owner_security import record_login
        engine=create_engine("sqlite://")
        Streamer.__table__.create(engine)
        OwnerSecurityEvent.__table__.create(engine)
        try:
            with Session(engine) as db:
                db.add(Streamer(id=1,name="Other Tenant",slug="other-tenant"))
                db.add(OwnerSecurityEvent(scope="streamer",streamer_id=1,account_id=1,
                    successful=True,created_at=datetime.now(timezone.utc)))
                db.commit()
                settings=SimpleNamespace(OWNER_LOGIN_IP_ENABLED=False,OWNER_LOGIN_IP_KEY=None)
                with patch("backend.app.services.owner_security.get_settings",return_value=settings):
                    record_login(db,SimpleNamespace(client=None),"streamer",False,2,2)
                row=db.query(OwnerSecurityEvent).one()
                self.assertEqual(row.streamer_id,1)
                self.assertTrue(row.successful)
                self.assertIsNone(db.get(Streamer,2))
        finally:
            engine.dispose()

class OwnerApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from sqlalchemy.pool import StaticPool
        from backend.app.api import owner_control
        from backend.app.database.dependencies import get_db
        from backend.app.models.platform_session import PlatformSession
        from backend.app.services.password_service import hash_password
        from backend.app.services.platform_session_service import hash_platform_session_token
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        for model in (Streamer,DashboardAccount,DashboardSession,PlatformAccount,PlatformSession,User,KickConnection,AuditLog,OwnerSecurityEvent):
            model.__table__.create(self.engine)
        self.settings=SimpleNamespace(PLATFORM_SESSION_SECRET=SecretStr('test-key-for-session-hashing-only'),OWNER_LOGIN_IP_ENABLED=False,OWNER_LOGIN_IP_KEY=None)
        self.settings_patch=patch('backend.app.services.platform_session_service.get_settings',return_value=self.settings);self.settings_patch.start();self.addCleanup(self.settings_patch.stop)
        self.ip_patch=patch('backend.app.api.owner_control.get_settings',return_value=self.settings);self.ip_patch.start();self.addCleanup(self.ip_patch.stop)
        now=datetime.now(timezone.utc)
        with Session(self.engine) as db:
            db.add_all([Streamer(id=1,name='A',slug='a'),Streamer(id=2,name='B',slug='b'),PlatformAccount(id=1,username='owner',password_hash=hash_password('test-password-only'),is_active=True)])
            db.add_all([DashboardAccount(id=1,streamer_id=1,username='staff-a',password_hash='not-returned',role='owner',is_active=True),DashboardAccount(id=2,streamer_id=2,username='staff-b',password_hash='not-returned',role='owner',is_active=True),User(id=1,streamer_id=1,discord_id='123',kick_username='member-a',rainbet_username='a',status='approved'),User(id=2,streamer_id=2,discord_id='456',kick_username='member-b',rainbet_username='b',status='approved')])
            db.add_all([DashboardSession(id=1,dashboard_account_id=1,streamer_id=1,session_token_hash='a'*64,expires_at=now+timedelta(days=1)),DashboardSession(id=2,dashboard_account_id=2,streamer_id=2,session_token_hash='b'*64,expires_at=now+timedelta(days=1)),PlatformSession(id=1,platform_account_id=1,session_token_hash=hash_platform_session_token('test-owner-cookie'),expires_at=now+timedelta(days=1))]);db.commit()
        app=FastAPI();app.include_router(owner_control.router)
        def session():
            with Session(self.engine) as db: yield db
        app.dependency_overrides[get_db]=session
        self.client=ASGITestClient(app);self.owner={'Cookie':'platform_session=test-owner-cookie'}
    def tearDown(self): self.client.close(); self.engine.dispose()
    def test_streamer_cookie_denied(self):
        for suffix in ('hierarchy','streamers/1/staff','streamers/1/members','streamers/1/sessions','security'):
            self.assertEqual(self.client.get('/platform/control/'+suffix,headers={'Cookie':'dashboard_session=viewer'}).status_code,401)
        self.assertEqual(self.client.post('/platform/control/streamers/1/sessions/1/revoke',headers={'Cookie':'dashboard_session=viewer'},json={'password':'test-password-only'}).status_code,401)
    def test_hierarchy_and_minimized_data(self):
        res=self.client.get('/platform/control/hierarchy',headers=self.owner);self.assertEqual(res.status_code,200);self.assertEqual(res.headers['cache-control'],'no-store');self.assertEqual(res.json()['total'],2)
        res=self.client.get('/platform/control/streamers/1/members',headers=self.owner);self.assertEqual(res.status_code,200);self.assertEqual(res.json()['members'][0]['kick_username'],'member-a');self.assertNotIn('member-b',res.text)
        res=self.client.get('/platform/control/streamers/1/staff',headers=self.owner);self.assertEqual(res.status_code,200);self.assertNotIn('password_hash',res.text);self.assertNotIn('not-returned',res.text)
    def test_revoke_requires_password_and_matching_tenant(self):
        base='/platform/control/streamers/1/sessions/'
        self.assertEqual(self.client.post(base+'1/revoke',headers=self.owner,json={'password':'wrong'}).status_code,403)
        self.assertEqual(self.client.post(base+'2/revoke',headers=self.owner,json={'password':'test-password-only'}).status_code,404)
        self.assertEqual(self.client.post(base+'1/revoke',headers=self.owner,json={'password':'test-password-only'}).status_code,200)
        with Session(self.engine) as db:
            self.assertIsNotNone(db.get(DashboardSession,1).revoked_at);self.assertIsNone(db.get(DashboardSession,2).revoked_at)
            self.assertEqual(db.query(AuditLog).one().streamer_id,None)
    def test_status_protects_last_owner_and_revokes_staff(self):
        base='/platform/control/streamers/1/staff/1/status'
        data={'password':'test-password-only','active':False}
        self.assertEqual(self.client.post(base,headers=self.owner,json=data).status_code,409)
        self.assertEqual(self.client.post('/platform/control/streamers/1/staff/2/status',headers=self.owner,json=data).status_code,404)
        with Session(self.engine) as db:
            db.add(DashboardAccount(id=3,streamer_id=1,username='other-owner',role='owner',password_hash='not-returned',is_active=True));db.commit()
        self.assertEqual(self.client.post(base,headers=self.owner,json=data).status_code,200)
        with Session(self.engine) as db:
            self.assertFalse(db.get(DashboardAccount,1).is_active);self.assertIsNotNone(db.get(DashboardSession,1).revoked_at)
        data['active']=True
        self.assertEqual(self.client.post(base,headers=self.owner,json=data).status_code,200)
    def test_security_no_tokens(self):
        res=self.client.get('/platform/control/security',headers=self.owner);self.assertEqual(res.status_code,200);self.assertFalse(res.json()['ip_enabled']);self.assertEqual(res.headers['cache-control'],'no-store')


class ASGITestClient:
    """Minimal HTTP ASGI harness; no additional test-only dependency required."""
    def __init__(self, app): self.app = app
    def close(self): pass
    def get(self, path, headers=None): return self.request("GET",path,headers)
    def post(self, path, headers=None, json=None): return self.request("POST",path,headers,json)
    def request(self, method, path, headers=None, payload=None):
        import asyncio, json
        data=json.dumps(payload).encode() if payload is not None else b""
        encoded=[(k.lower().encode(),v.encode()) for k,v in (headers or {}).items()]
        if payload is not None: encoded.append((b"content-type",b"application/json"))
        scope={"type":"http","asgi":{"version":"3.0","spec_version":"2.4"},"http_version":"1.1","method":method,"scheme":"http","path":path,"raw_path":path.encode(),"query_string":b"","root_path":"","headers":encoded,"client":("127.0.0.1",1234),"server":("test",80)}
        messages=[]; received=False
        async def receive():
            nonlocal received
            if not received:
                received=True
                return {"type":"http.request","body":data,"more_body":False}
            return {"type":"http.disconnect"}
        async def send(message): messages.append(message)
        asyncio.run(self.app(scope,receive,send))
        start=next(m for m in messages if m["type"]=="http.response.start")
        body=b"".join(m.get("body",b"") for m in messages if m["type"]=="http.response.body").decode()
        return SimpleNamespace(status_code=start["status"],headers={k.decode():v.decode() for k,v in start["headers"]},text=body,json=lambda:json.loads(body))
