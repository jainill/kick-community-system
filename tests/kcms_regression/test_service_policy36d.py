import unittest
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from sqlalchemy.orm import Session
from fastapi import HTTPException
from backend.app.models.streamer import Streamer
from backend.app.models.dashboard_session import DashboardSession
from backend.app.models.audit_log import AuditLog
from backend.app.services.platform_operations import write_setting
from backend.app.services.service_policy import enforce_expirations,effective_permissions,enforce_dashboard_policy,DashboardPolicy
import test_owner_operations36c as fixture

class ServicePolicyTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.OperationsTests('test_plan_persistence_and_tenant_isolation');self.addCleanup(self.f.doCleanups);self.f.setUp()
        self.engine=self.f.engine
    def test_default_permissions(self):
        with Session(self.engine) as db:
            account=SimpleNamespace(role='owner',streamer_id=1,tab_permissions=[])
            self.assertIn('points-shop',effective_permissions(db,account));enforce_dashboard_policy(db,1,'/points-shop/shop/items')
    def test_policy_auth_and_tenant_isolation(self):
        path='streamers/1/dashboard-policy';payload={'password':'test-password-only','policy':{'disabled_sections':['points-shop'],'maintenance':False}}
        self.assertEqual(self.f.client.get('/platform/control/'+path,headers={'Cookie':'dashboard_session=viewer'}).status_code,401)
        self.assertEqual(self.f.post(path,{**payload,'password':'wrong'}).status_code,403)
        self.assertEqual(self.f.post(path,payload).status_code,200)
        self.assertEqual(self.f.get('streamers/2/dashboard-policy').json()['disabled_sections'],[])
        with Session(self.engine) as db:
            account=SimpleNamespace(role='owner',streamer_id=1,tab_permissions=[])
            self.assertNotIn('points-shop',effective_permissions(db,account))
            for path in ['/points-shop/shop/items','/dashboard/onboarding/configuration/import']:
                with self.assertRaises(HTTPException) as err: enforce_dashboard_policy(db,1,path)
                self.assertEqual(err.exception.status_code,403)
            enforce_dashboard_policy(db,2,'/points-shop/shop/items')
    def test_maintenance_and_restore(self):
        p='streamers/1/dashboard-policy';payload={'password':'test-password-only','policy':{'maintenance':True}}
        self.assertEqual(self.f.post(p,payload).status_code,200)
        with Session(self.engine) as db:
            with self.assertRaises(HTTPException) as err: enforce_dashboard_policy(db,1,'/auth/me')
            self.assertEqual(err.exception.status_code,503);enforce_dashboard_policy(db,2,'/auth/me')
        self.assertEqual(self.f.post(p,{'password':'test-password-only','policy':{}}).status_code,200)
        with Session(self.engine) as db:enforce_dashboard_policy(db,1,'/auth/me')
    def test_immediate_opt_in_expiry(self):
        expired=(datetime.now(timezone.utc)-timedelta(days=1)).isoformat()
        res=self.f.post('streamers/1/service-plan',{'password':'test-password-only','plan':{'name':'Trial','expires_at':expired,'auto_suspend':True}})
        self.assertEqual(res.status_code,200)
        with Session(self.engine) as db:
            self.assertFalse(db.get(Streamer,1).is_active);self.assertTrue(db.get(Streamer,2).is_active)
            self.assertIsNotNone(db.get(DashboardSession,1).revoked_at);self.assertIsNone(db.get(DashboardSession,2).revoked_at)
            self.assertEqual(enforce_expirations(db),0)
        self.assertTrue(any(r['action']=='platform_service_expired' for r in self.f.get('operations/audit').json()['events']))
    def test_future_expiry_and_no_auto_reactivate(self):
        now=datetime.now(timezone.utc)
        with Session(self.engine) as db:
            write_setting(db,1,'plan',{'expires_at':(now+timedelta(minutes=1)).isoformat(),'auto_suspend':True});db.commit()
            self.assertEqual(enforce_expirations(db,now),0);self.assertEqual(enforce_expirations(db,now+timedelta(minutes=2)),1)
            write_setting(db,1,'plan',{'expires_at':(now+timedelta(days=1)).isoformat(),'auto_suspend':True});db.commit()
            self.assertEqual(enforce_expirations(db,now),0);self.assertFalse(db.get(Streamer,1).is_active)
    def test_invalid_features(self):
        with self.assertRaises(ValueError): DashboardPolicy(disabled_sections=['owner'])

    def test_authenticated_dashboard_guard(self):
        from unittest.mock import patch
        from backend.app.api.auth_dependencies import get_current_dashboard_user
        req=SimpleNamespace(cookies={'dashboard_session':'test'},url=SimpleNamespace(path='/points-shop/points/overview'))
        with Session(self.engine) as db:
            write_setting(db,1,'dashboard_policy',{'disabled_sections':['points-shop','predictions']});db.commit()
            with patch('backend.app.api.auth_dependencies.validate_dashboard_session',return_value=db.get(DashboardSession,1)):
                with self.assertRaises(HTTPException) as err:get_current_dashboard_user(req,db)
                self.assertEqual(err.exception.status_code,403)
                req.url.path='/bonus-hunts/prediction-settings'
                with self.assertRaises(HTTPException):get_current_dashboard_user(req,db)
                req.url.path='/auth/me';self.assertEqual(get_current_dashboard_user(req,db).id,1)
            with patch('backend.app.api.auth_dependencies.validate_dashboard_session',return_value=db.get(DashboardSession,2)):
                req.url.path='/points-shop/points/overview';self.assertEqual(get_current_dashboard_user(req,db).id,2)
