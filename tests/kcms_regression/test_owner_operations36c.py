import unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from sqlalchemy.orm import Session
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.dashboard_session import DashboardSession
from backend.app.models.system_setting import SystemSetting
from backend.app.models.community_registration import CommunityRegistrationEvent
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.models.audit_log import AuditLog
from backend.app.models.webhook_event import WebhookEvent
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.services.password_service import verify_password
from backend.app.services.platform_operations import ServicePlan, Notice, active_notice, list_backups, write_setting, plan_status
import test_owner_control36 as fixtures

class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.OwnerApiTests('test_hierarchy_and_minimized_data')
        self.addCleanup(self.fixture.doCleanups);self.fixture.setUp();self.addCleanup(self.fixture.tearDown)
        self.engine=self.fixture.engine;self.client=self.fixture.client;self.owner=self.fixture.owner
        for model in (SystemSetting,CommunityRegistrationEvent,WebhookEvent,NotificationDelivery): model.__table__.create(self.engine)
    def post(self,path,data): return self.client.post('/platform/control/'+path,headers=self.owner,json=data)
    def get(self,path): return self.client.get('/platform/control/'+path,headers=self.owner)
    def test_all_operations_denied_to_streamer(self):
        for path in ['operations/health','operations/audit','operations/backups','operations/alerts','streamers/1/service-plan','streamers/1/announcement']:
            self.assertEqual(self.client.get('/platform/control/'+path,headers={'Cookie':'dashboard_session=viewer'}).status_code,401)
        for path,data in [('streamers/1/staff/1/reset-password',{'new_password':'new-password-123'}),('streamers/1/service-plan',{'plan':{'name':'Test'}}),('streamers/1/announcement',{})]:
            self.assertEqual(self.client.post('/platform/control/'+path,headers={'Cookie':'dashboard_session=viewer'},json={'password':'test-password-only',**data}).status_code,401)
    def test_reset_password_and_revoke_only_target(self):
        path='streamers/1/staff/1/reset-password';data={'password':'test-password-only','new_password':'new-password-123'}
        self.assertEqual(self.post(path,{**data,'password':'wrong'}).status_code,403)
        self.assertEqual(self.post('streamers/1/staff/2/reset-password',data).status_code,404)
        self.assertEqual(self.post(path,{**data,'new_password':'short'}).status_code,422)
        res=self.post(path,data);self.assertEqual(res.status_code,200);self.assertNotIn(data['new_password'],res.text)
        with Session(self.engine) as db:
            self.assertTrue(verify_password(data['new_password'],db.get(DashboardAccount,1).password_hash));self.assertIsNotNone(db.get(DashboardSession,1).revoked_at);self.assertIsNone(db.get(DashboardSession,2).revoked_at)
            event=db.query(AuditLog).one();self.assertIsNone(event.streamer_id);self.assertIsNone(event.after_data)
    def test_plan_persistence_and_tenant_isolation(self):
        expired=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
        self.assertEqual(self.post('streamers/1/service-plan',{'password':'test-password-only','plan':{'name':'Standard','expires_at':expired}}).status_code,200)
        self.assertTrue(self.get('streamers/1/service-plan').json()['expired']);self.assertEqual(self.get('streamers/2/service-plan').json()['name'],'')
        with Session(self.engine) as db:
            from backend.app.models.streamer import Streamer
            self.assertTrue(db.get(Streamer,1).is_active)
    def test_notice_window_scope_and_clear(self):
        now=datetime.now(timezone.utc);n={'title':'Maintenance','message':'Planned downtime','starts_at':(now-timedelta(minutes=1)).isoformat(),'ends_at':(now+timedelta(hours=1)).isoformat()};data={'password':'test-password-only','notice':n}
        self.assertEqual(self.post('streamers/1/announcement',data).status_code,200)
        with Session(self.engine) as db:
            self.assertEqual(active_notice(db,1,now)['title'],'Maintenance');self.assertIsNone(active_notice(db,2,now));self.assertIsNone(active_notice(db,1,now+timedelta(hours=2)))
        self.assertEqual(self.post('streamers/1/announcement',{**data,'all_streamers':True}).json()['updated'],2)
        with Session(self.engine) as db:self.assertIsNotNone(active_notice(db,2,now))
        self.assertEqual(self.post('streamers/1/announcement',{'password':'test-password-only','notice':None,'all_streamers':True}).status_code,200)
        with Session(self.engine) as db:self.assertIsNone(active_notice(db,1,now));self.assertIsNone(active_notice(db,2,now))
    def test_invalid_date_windows(self):
        with self.assertRaises(ValueError):ServicePlan(name='test',expires_at='2026-01-01T00:00:00')
        with self.assertRaises(ValueError):Notice(title='a',message='b',starts_at='2026-01-02T00:00:00Z',ends_at='2026-01-01T00:00:00Z')
    def test_health_minimal_and_audit_without_payload(self):
        res=self.get('operations/health');self.assertEqual(res.status_code,200);self.assertEqual(res.json()['database'],'up');self.assertEqual(res.headers['cache-control'],'no-store')
        with Session(self.engine) as db:
            db.add(AuditLog(actor_platform_account_id=1,action='test',after_data={'secret':'do-not-return'}));db.commit()
        res=self.get('operations/audit');self.assertEqual(res.status_code,200);self.assertNotIn('do-not-return',res.text)
    def test_security_event_alerts_no_ips(self):
        now=datetime.now(timezone.utc)
        with Session(self.engine) as db:
            db.add_all([CommunityRegistrationEvent(streamer_id=1,event_type='identity_mismatch',encrypted_ip='private-value',created_at=now),CommunityRegistrationEvent(streamer_id=1,event_type='registration_completed',created_at=now),OwnerSecurityEvent(scope='platform',successful=False,created_at=now)]);db.commit()
        res=self.get('operations/alerts');self.assertEqual(res.status_code,200);self.assertEqual(res.json()['registration_total'],1);self.assertEqual(res.json()['failed_logins'],1);self.assertNotIn('private-value',res.text)
    def test_backup_catalog_filters_nonarchives(self):
        with TemporaryDirectory() as d:
            root=Path(d);p=root/'batch-test';p.mkdir();(p/'example.dump').write_bytes(b'fake archive');(p/'secret.txt').write_text('secret');(p/'empty.dump').touch()
            result=list_backups(root);self.assertEqual(len(result),1);self.assertEqual(result[0]['archive'],'example.dump');self.assertNotIn(d,str(result));self.assertNotIn('secret',str(result))
