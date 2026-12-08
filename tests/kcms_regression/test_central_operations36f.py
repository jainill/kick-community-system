import unittest
from datetime import datetime,timedelta,timezone
import test_owner_operations36c as fixture

class CentralOperationsTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.OperationsTests('test_plan_persistence_and_tenant_isolation')
        self.addCleanup(self.f.doCleanups);self.f.setUp()
    def post(self,path,**data):
        return self.f.post(path,{'password':'test-password-only',**data})
    def policy(self,i): return self.f.get(f'streamers/{i}/dashboard-policy').json()
    def test_specific_pause_and_resume_preserve_features(self):
        self.assertEqual(self.post('streamers/1/dashboard-features',disabled_sections=['giveaways']).status_code,200)
        self.assertEqual(self.post('operations/maintenance',streamer_id=1,enabled=True).json()['updated'],1)
        self.assertTrue(self.policy(1)['maintenance']);self.assertFalse(self.policy(2)['maintenance'])
        self.assertEqual(self.post('streamers/1/dashboard-features',disabled_sections=['commands']).status_code,200)
        self.assertTrue(self.policy(1)['maintenance'])
        self.assertEqual(self.post('operations/maintenance',streamer_id=1,enabled=False).status_code,200)
        self.assertFalse(self.policy(1)['maintenance']);self.assertEqual(self.policy(1)['disabled_sections'],['commands'])
    def test_all_and_directory(self):
        self.assertEqual(self.post('operations/maintenance',streamer_id=None,enabled=True).json()['updated'],2)
        res=self.f.get('operations/targets');self.assertEqual(res.headers['cache-control'],'no-store');self.assertEqual(sum(t['maintenance'] for t in res.json()['streamers']),2)
        self.assertEqual(self.post('operations/maintenance',streamer_id=None,enabled=False).json()['updated'],2)
    def test_notice_scope_and_clear(self):
        now=datetime.now(timezone.utc);n={'title':'Notice','message':'Test','starts_at':now.isoformat(),'ends_at':(now+timedelta(hours=1)).isoformat()}
        self.assertEqual(self.post('operations/announcements',streamer_id=2,notice=n).json()['updated'],1)
        self.assertIsNone(self.f.get('streamers/1/announcement').json()['notice'])
        self.assertEqual(self.post('operations/announcements',streamer_id=None,notice=n).json()['updated'],2)
        self.assertEqual(self.post('operations/announcements',streamer_id=2,notice=None).status_code,200)
        self.assertIsNotNone(self.f.get('streamers/1/announcement').json()['notice'])
    def test_owner_only_and_password(self):
        self.assertEqual(self.f.client.get('/platform/control/operations/targets').status_code,401)
        for path,data in [('operations/maintenance',{'streamer_id':None,'enabled':True}),('operations/announcements',{'streamer_id':None,'notice':None}),('streamers/1/dashboard-features',{'disabled_sections':[]})]:
            self.assertEqual(self.f.client.post('/platform/control/'+path,json={'password':'test-password-only',**data}).status_code,401)
            self.assertEqual(self.f.post(path,{'password':'wrong',**data}).status_code,403)
        self.assertEqual(self.post('operations/maintenance',streamer_id=999,enabled=True).status_code,404)
        self.assertEqual(self.post('operations/maintenance',enabled=True).status_code,422)
        self.assertEqual(self.post('operations/announcements',streamer_id=None).status_code,422)
