import hashlib
import hmac
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
from pydantic import SecretStr
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.platform_session import PlatformSession
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.services.platform_session_service import hash_platform_session_token


class PasswordOnlyTests(unittest.TestCase):
    def test_migration_removes_fields_preserves_accounts_and_revokes_sessions(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        engine = create_engine('sqlite://')
        with engine.begin() as conn:
            conn.execute(text('CREATE TABLE platform_accounts (id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT)'))
            conn.execute(text("INSERT INTO platform_accounts VALUES (1, 'owner', 'unchanged')"))
            conn.execute(text('CREATE TABLE platform_sessions (id INTEGER PRIMARY KEY, revoked_at DATETIME)'))
            conn.execute(text('INSERT INTO platform_sessions VALUES (1, NULL)'))
            with Operations.context(MigrationContext.configure(conn)):
                for name in ('c37a01f2b393_owner_totp_counter','c37b01f2b394_owner_email_otp','c37c01f2b395_password_only'):
                    import_module('backend.alembic.versions.'+name).upgrade()
                self.assertEqual({c['name'] for c in inspect(conn).get_columns('platform_accounts')}, {'id','username','password_hash'})
                self.assertEqual(conn.execute(text('SELECT password_hash FROM platform_accounts')).scalar(), 'unchanged')
                self.assertIsNotNone(conn.execute(text('SELECT revoked_at FROM platform_sessions')).scalar())
                import_module('backend.alembic.versions.c37c01f2b395_password_only').downgrade()
                self.assertEqual(conn.execute(text('SELECT email_otp_attempts FROM platform_accounts')).scalar(),0)
                self.assertIsNotNone(conn.execute(text('SELECT revoked_at FROM platform_sessions')).scalar())
        engine.dispose()

    def test_old_password_token_not_reusable(self):
        key=b'test-key'; token='old-token'
        old=hmac.new(key,token.encode(),hashlib.sha256).hexdigest()
        with patch('backend.app.services.platform_session_service.get_settings',return_value=SimpleNamespace(PLATFORM_SESSION_SECRET=SecretStr(key.decode()))):
            self.assertNotEqual(hash_platform_session_token(token),old)

    def test_ui_and_settings_no_verification_inputs(self):
        root=Path(__file__).resolve().parents[2]
        for name in ('dashboard/src/App.tsx','dashboard/src/services/api.ts','backend/app/core/config.py','backend/app/api/platform_auth.py'):
            content=(root/name).read_text()
            for forbidden in ('PLATFORM_2FA_MODE','PLATFORM_TOTP_SECRET','emailChallenge','verification_required','setOtp','one-time-code'):
                self.assertNotIn(forbidden,content)


class PasswordOnlyApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from backend.app.api import platform_auth
        from backend.app.database.dependencies import get_db
        from backend.app.services.password_service import hash_password
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        for model in (PlatformAccount,PlatformSession,OwnerSecurityEvent):
            model.__table__.create(self.engine)
        with Session(self.engine) as db:
            db.add(PlatformAccount(id=1,username='owner',password_hash=hash_password('test-password-only')));db.commit()
        settings=SimpleNamespace(PLATFORM_SESSION_SECRET=SecretStr('test-key'),PLATFORM_SESSION_MAX_AGE=3600,DASHBOARD_SESSION_HTTPS_ONLY=False,OWNER_LOGIN_IP_ENABLED=False,OWNER_LOGIN_IP_KEY=None,OWNER_EMAIL_LOGIN_ALERTS=True,PLATFORM_EMAIL_USERNAME='owner')
        for module in ('api.platform_auth','api.platform_auth_dependencies','services.platform_session_service','services.owner_security'):
            p=patch('backend.app.'+module+'.get_settings',return_value=settings);p.start();self.addCleanup(p.stop)
        p=patch('backend.app.api.platform_auth.notify_owner_login');self.notice=p.start();self.addCleanup(p.stop)
        app=FastAPI();app.include_router(platform_auth.router)
        def session():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=session
        self.client=TestClient(app);self.addCleanup(self.client.close);self.addCleanup(self.engine.dispose)
    def login(self,password='test-password-only'):
        return self.client.post('/platform/auth/login',json={'username':'owner','password':password})
    def test_password_only_login_notice_and_logout(self):
        res=self.login();self.assertEqual(res.status_code,200);self.assertIn('platform_session',res.cookies);self.assertNotIn('verification_required',res.json());self.notice.assert_called_once()
        self.assertEqual(self.client.get('/platform/auth/me').status_code,200)
        self.assertEqual(self.client.post('/platform/auth/logout').status_code,200)
        self.assertEqual(self.client.get('/platform/auth/me').status_code,401)
    def test_failures_block_password_only_login(self):
        for _ in range(10):self.assertEqual(self.login('wrong-password').status_code,401)
        self.assertEqual(self.login().status_code,429);self.notice.assert_not_called()
        self.assertNotIn('platform_session',self.client.cookies)

class RestoreSafetyTests(unittest.TestCase):
    def test_checksum_and_target_guard(self):
        import tempfile
        from scripts.verify_database_restore import verify_archive, restore_args
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'backup.dump';p.write_bytes(b'test archive')
            p.with_suffix('.sha256').write_text(hashlib.sha256(p.read_bytes()).hexdigest())
            self.assertEqual(verify_archive(p),p.resolve())
            p.write_bytes(b'tampered')
            with self.assertRaises(ValueError):verify_archive(p)
        s=SimpleNamespace(DB_NAME='kick_community',DB_HOST='localhost',DB_PORT=5432)
        with self.assertRaises(ValueError):restore_args('pg_restore',s,'test','kick_community','backup.dump')
        args=restore_args('pg_restore',s,'test','kcms_restore_test_dummy','backup.dump')
        self.assertEqual(args[args.index('--dbname')+1],'kcms_restore_test_dummy')
        self.assertNotIn('--create',args);self.assertNotIn('--clean',args)
