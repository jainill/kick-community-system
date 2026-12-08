import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from pydantic import SecretStr
from fastapi import HTTPException
from backend.app.services.owner_email import validate_email_settings
from backend.app.services.platform_access_security import validate_owner_security
from backend.app.services.registration_vpn import classify, vpn_mode

class OwnerEmailTests(unittest.TestCase):
    def setUp(self):
        self.s=SimpleNamespace(PLATFORM_EMAIL_USERNAME='owner', PLATFORM_EMAIL_RECIPIENT='owner@example.com', SMTP_FROM='sender@example.com', SMTP_HOST='smtp.example.com', SMTP_PORT=587, SMTP_USERNAME='sender', SMTP_PASSWORD=SecretStr('test'), SMTP_SECURITY='starttls', PLATFORM_SESSION_SECRET=SecretStr('test-key'))
    def test_email_configuration(self):
        validate_email_settings(self.s)
        self.s.SMTP_SECURITY='plain'
        with self.assertRaises(RuntimeError):validate_email_settings(self.s)
    def test_vpn_response_and_configuration(self):
        self.assertEqual(vpn_mode(SimpleNamespace()),'disabled')
        with self.assertRaises(RuntimeError):vpn_mode(SimpleNamespace(COMMUNITY_VPN_MODE='monitor'))
        data={'status':'ok','8.8.8.8':{'detections':{'vpn':True,'proxy':False,'tor':False,'confidence':95}}}
        self.assertEqual(classify(data,'8.8.8.8'),'detected')
        data['8.8.8.8']['detections']['confidence']=40
        self.assertEqual(classify(data,'8.8.8.8'),'uncertain')
        data['8.8.8.8']['detections']['vpn']=False
        self.assertEqual(classify(data,'8.8.8.8'),'clear')
        self.assertEqual(classify(data,'1.1.1.1'),'unavailable')
        self.assertEqual(classify({'status':'denied'},'8.8.8.8'),'unavailable')

    def test_migration(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from sqlalchemy import inspect, text, create_engine
        engine=create_engine('sqlite://')
        migration=import_module('backend.alembic.versions.c37b01f2b394_owner_email_otp')
        with engine.begin() as conn:
            conn.execute(text('CREATE TABLE platform_accounts (id INTEGER PRIMARY KEY)'))
            conn.execute(text('INSERT INTO platform_accounts VALUES (1)'))
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                self.assertEqual(conn.execute(text('SELECT email_otp_attempts FROM platform_accounts')).scalar(),0)
                migration.downgrade()
                self.assertEqual([c['name'] for c in inspect(conn).get_columns('platform_accounts')],['id'])
        engine.dispose()
    def test_login_notice_is_private_and_failure_nonfatal(self):
        from backend.app.services.owner_email import notify_owner_login
        with patch('backend.app.services.owner_email.deliver') as mail:
            notify_owner_login(self.s)
            self.assertIn('sign-in succeeded',mail.call_args.args[2])
            self.assertNotIn('test-key',mail.call_args.args[2])
        with patch('backend.app.services.owner_email.deliver',side_effect=OSError):
            notify_owner_login(self.s)
    def test_retention_does_not_touch_manual_or_latest_backups(self):
        import tempfile, os, hashlib
        from pathlib import Path
        from scripts.kcms_database_backup import prune_scheduled
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('kcms-scheduled-1','kcms-scheduled-2','kcms-scheduled-3','kcms-batch37-1'):
                p=root/(name+'.dump');p.write_bytes(b'test')
                p.with_suffix('.sha256').write_text(hashlib.sha256(b'test').hexdigest())
                os.utime(p,(1,1))
            prune_scheduled(root,7,now=1000000)
            self.assertFalse((root/'kcms-scheduled-1.dump').exists())
            self.assertTrue((root/'kcms-scheduled-2.dump').exists())
            self.assertTrue((root/'kcms-batch37-1.dump').exists())
