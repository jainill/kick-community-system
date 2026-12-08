import unittest
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from backend.app.models.streamer import Streamer
from backend.app.services.service_policy import enforce_expirations
import test_owner_operations36c as fixture

class ServiceModeTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.OperationsTests('test_plan_persistence_and_tenant_isolation')
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
    def save(self, mode, expiry):
        return self.f.post('streamers/1/service-plan', {'password':'test-password-only','plan':{'name':'Monthly','expires_at':expiry,'auto_suspend':mode}})
    def test_manual_expired_plan_stays_active(self):
        expiry=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
        self.assertEqual(self.save(False,expiry).status_code,200)
        data=self.f.get('streamers/1/service-plan').json()
        self.assertFalse(data['auto_suspend']);self.assertTrue(data['expired']);self.assertEqual(data['name'],'Monthly')
        with Session(self.f.engine) as db:
            self.assertEqual(enforce_expirations(db),0);self.assertTrue(db.get(Streamer,1).is_active)
    def test_switch_to_manual_does_not_reactivate(self):
        expiry=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
        self.assertEqual(self.save(True,expiry).status_code,200)
        self.assertEqual(self.save(False,expiry).status_code,200)
        with Session(self.f.engine) as db:
            self.assertFalse(db.get(Streamer,1).is_active);self.assertTrue(db.get(Streamer,2).is_active)
