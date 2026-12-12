"""Isolated registration and owner tools regression checks, with synthetic SQLite rows only."""
import os
import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
from urllib.parse import urlsplit, parse_qs
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from pydantic import SecretStr
from fastapi import FastAPI, HTTPException
from cryptography.fernet import Fernet
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.community_registration import CommunityRegistrationSession as Pending, CommunityRegistrationEvent as Event
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.audit_log import AuditLog
from backend.app.services.community_registration import issue,session,rotate,confirm_discord,pending_for_discord,RegistrationError,now,cleanup
from backend.app.services.registration_indicators import collect,protected,cookie_name
from test_web_registration36b import LocalClient, settings, A, B, G, G2, ORIGIN

# Keep imports independent of any real project credentials or PostgreSQL connections.
# connection.py imports the model inventory, but these tests use an isolated SQLite engine.
import sqlalchemy
with patch.dict(os.environ,{'DB_USER':'synthetic','DB_PASSWORD':'synthetic','DB_NAME':'synthetic','KICK_CM_ENV_FILE':'__nonexistent_test_env__.env'}):
    from backend.app.core.config import get_settings
    get_settings.cache_clear()
    with patch.object(sqlalchemy,'create_engine',return_value=create_engine('sqlite://')):
        from backend.app.api import community_registration as reg_api
        from backend.app.api import owner_database as owner_api
        from backend.app.database.dependencies import get_db
    get_settings.cache_clear()

C='100000000000000003'

class ConsolidatedTests(unittest.TestCase):
    def setUp(self):
        from sqlalchemy.pool import StaticPool
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        for m in (Streamer,User,PlatformAccount,AuditLog,Pending,Event):m.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.db.add_all([Streamer(id=1,name='A',slug='a',discord_guild_id=G),Streamer(id=2,name='B',slug='b',discord_guild_id=G2)])
        self.db.add(PlatformAccount(id=1,username='owner',password_hash='not-a-real-secret'));self.db.commit()
        self.owner=self.db.get(PlatformAccount,1)
        self.s=settings();self.s.COMMUNITY_REGISTRATION_BOT_CONFIRMATION=True;self.s.PLATFORM_SESSION_SECRET=SecretStr('test-only-secret-'*3)
        self.req=SimpleNamespace(client=SimpleNamespace(host='8.8.8.8'),cookies={},headers={'user-agent':'Mozilla Windows','x-forwarded-for':'1.1.1.1'})
    def tearDown(self):self.db.close();self.engine.dispose()
    def ticket(self,who=A,guild=G):return parse_qs(urlsplit(issue(self.db,guild,who,self.s)).query)['ticket'][0]
    def pending(self,who=A,guild=G,kick='kick',rain='rain',browser=None,network=None):
        ticket=self.ticket(who,guild);row=session(self.db,ticket,'issued');rotate(row,'bot_form');row.stage='pending';row.pending_kick=kick;row.pending_rainbet=rain;row.pending_browser=browser;row.pending_network_match=network;self.db.commit();return ticket
    def test_no_oauth_secret_required_in_bot_mode(self):
        self.s.DISCORD_CLIENT_SECRET=None;self.s.DISCORD_CLIENT_ID=None;self.assertTrue(self.ticket())
    def test_link_alone_not_registration(self):
        t=self.pending();self.assertEqual(self.db.query(User).count(),0)
        with self.assertRaises(RegistrationError):confirm_discord(self.db,t,G,B,self.s)
        self.db.rollback()
        with self.assertRaises(RegistrationError):confirm_discord(self.db,t,G2,A,self.s)
        self.db.rollback();self.assertEqual(self.db.query(User).count(),0)
    def test_confirm_once_and_clear_pending(self):
        t=self.pending(browser='b'*64);self.assertEqual(confirm_discord(self.db,t,G,A,self.s),'approved')
        row=self.db.query(Pending).one();self.assertEqual(row.stage,'consumed');self.assertIsNone(row.pending_kick);self.assertIsNone(row.confirmation_hash)
        self.assertEqual(self.db.query(Event).one().browser_match,'b'*64)
        with self.assertRaises(RegistrationError):confirm_discord(self.db,t,G,A,self.s)
    def test_expired_and_suspended(self):
        t=self.pending();row=pending_for_discord(self.db,t,G,A);row.expires_at=now()-timedelta(seconds=1);self.db.commit()
        with self.assertRaises(RegistrationError):confirm_discord(self.db,t,G,A,self.s)
        self.db.rollback();cleanup(self.db);self.assertEqual(self.db.query(Pending).count(),0)
        t=self.pending();self.db.get(Streamer,1).is_active=False;self.db.commit()
        with self.assertRaises(RegistrationError):confirm_discord(self.db,t,G,A,self.s)
    def test_duplicate_rules_and_indicators_do_not_block(self):
        t=self.pending(browser='a'*64);confirm_discord(self.db,t,G,A,self.s)
        t=self.pending(B,kick='other',rain='other',browser='a'*64);self.assertEqual(confirm_discord(self.db,t,G,B,self.s),'approved')
        t=self.pending(C,kick='other',rain='different');self.assertEqual(confirm_discord(self.db,t,G,C,self.s),'review')
    def test_consent_and_tenant_separation(self):
        no=collect(self.req,self.s,1,False);self.assertIsNone(no['browser']);self.assertIsNone(no['cookie']);self.assertIsNone(no['device']);self.assertIsNone(no['network'])
        yes=collect(self.req,self.s,1,True);self.assertEqual(yes['device'],'desktop');self.assertNotEqual(yes['browser'],yes['cookie'])
        self.req.cookies[cookie_name(1)]=yes['cookie'];self.assertEqual(collect(self.req,self.s,1,True)['browser'],yes['browser'])
        self.assertNotEqual(protected(self.s,2,'browser',yes['cookie']),yes['browser']);self.assertIsNone(collect(self.req,self.s,2,False)['browser'])
    def test_ip_capture_remains_opt_in_configuration_and_ignores_headers(self):
        self.assertIsNone(collect(self.req,self.s,1,True)['network'])
        self.s.COMMUNITY_REGISTRATION_IP_ENABLED=True;self.s.COMMUNITY_REGISTRATION_IP_KEY=SecretStr(Fernet.generate_key().decode())
        result=collect(self.req,self.s,1,True);self.assertEqual(result['network'],protected(self.s,1,'network','8.8.8.8'))
        self.assertNotIn('8.8.8.8',result['ip']);self.assertIsNone(collect(self.req,self.s,1,False)['network'])
    def test_web_submit_completes_registration(self):
        app=FastAPI();app.include_router(reg_api.router)
        def db_dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        with patch.object(reg_api,'get_settings',return_value=self.s),patch.object(reg_api,'membership',new_callable=AsyncMock),patch.object(reg_api,'discord_identity',new_callable=AsyncMock) as oauth:
            with LocalClient(app) as client:
                t=self.ticket();res=client.get('/community-registration/start',params={'ticket':t});self.assertEqual(res.status_code,303);self.assertEqual(res.headers['location'],'/community-registration/form')
                form=client.get('/community-registration/form').text;self.assertNotIn('type="checkbox"',form);self.assertNotIn('confirm once',form);self.assertEqual(form.count('type="submit"'),1);self.assertNotIn('recognition',form)
                proof=__import__('re').search(r'name="form_proof" value="([^"]+)"',form).group(1)
                self.assertEqual(client.post('/community-registration/complete',data={'kick':'k','rainbet':'r'},headers={'origin':'https://wrong.test'}).status_code,403)
                payload={'kick':'k','rainbet':'r','form_proof':proof}
                for headers in ({'origin':'https://wrong.test'},{'origin':'null','sec-fetch-site':'cross-site'},{'origin':'null','referer':'https://wrong.test/' }):
                    self.assertEqual(client.post('/community-registration/complete',data=payload,headers=headers).status_code,403)
                self.assertEqual(client.post('/community-registration/complete',data={**payload,'form_proof':'wrong'},headers={'origin':'null'}).status_code,403)
                result=client.post('/community-registration/complete',data=payload,headers={'origin':'null'});self.assertEqual(result.status_code,200);self.assertIn('Registration completed successfully!',result.text)
                self.assertEqual(self.db.query(User).count(),1);self.assertEqual(self.db.query(Pending).one().stage,'consumed');self.assertIsNone(self.db.query(Event).one().browser_match);oauth.assert_not_called()
                self.assertEqual(client.post('/community-registration/complete',data=payload,headers={'origin':'null'}).status_code,403)
                self.assertEqual(self.db.query(User).count(),1)
    def test_intelligence_never_returns_raw_identifiers_or_other_tenants(self):
        for who,guild,k,r in [(A,G,'a','ra'),(B,G,'b','rb'),(C,G2,'c','rc')]:
            t=self.pending(who,guild,k,r,browser='match-value',network='network-value');confirm_discord(self.db,t,guild,who,self.s)
        output=owner_api.intelligence(1,0,50,self.db,self.owner)
        self.assertEqual(output['total'],2);self.assertTrue(all(row['browser_matches']==1 for row in output['records']));self.assertNotIn('match-value',str(output))
        selected=output['records'][0]['id'];matches=owner_api.match_details(selected,1,self.db,self.owner);self.assertEqual(len(matches['records']),1);self.assertNotIn('network-value',str(matches))
        with self.assertRaises(HTTPException):owner_api.match_details(selected,2,self.db,self.owner)
    def test_table_allowlist_and_bound_search(self):
        t=self.pending();confirm_discord(self.db,t,G,A,self.s)
        out=owner_api.records('users',0,50,1,'kick','id',False,self.db,self.owner)
        self.assertEqual(out['total'],1);self.assertNotIn('password_hash',out['columns'])
        for table in ('platform_accounts','platform_sessions','community_registration_events','users;DROP TABLE users'):
            with self.assertRaises(HTTPException):owner_api.records(table,0,50,None,'','id',False,self.db,self.owner)
        with self.assertRaises(HTTPException):owner_api.records('users',0,50,None,'','password_hash',False,self.db,self.owner)
    def test_new_routes_reject_unauthenticated_and_streamer_cookie(self):
        app=FastAPI();app.include_router(owner_api.router)
        def dep():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=dep
        with patch('backend.app.api.platform_auth_dependencies.get_settings',return_value=SimpleNamespace(PLATFORM_IP_ALLOWLIST=None)):
            with LocalClient(app) as client:
                for path in ['/platform/database/overview','/platform/database/intelligence?streamer_id=1','/platform/database/records/users','/platform/database/integrity']:
                    path=path.split('?')[0]
                    self.assertEqual(client.get(path,params={'streamer_id':1},headers={'Cookie':'dashboard_session=fake'}).status_code,401)
    def test_sensitive_actions_require_password_and_rate_limit(self):
        payload=SimpleNamespace(password='synthetic')
        with patch.object(owner_api,'verify_password',return_value=False):
            for _ in range(5):
                with self.assertRaises(HTTPException) as exc:owner_api.reauthenticate(self.db,self.owner,payload)
                self.assertEqual(exc.exception.status_code,403)
        with patch.object(owner_api,'verify_password',return_value=True):
            with self.assertRaises(HTTPException) as exc:owner_api.reauthenticate(self.db,self.owner,payload)
            self.assertEqual(exc.exception.status_code,429)
        self.assertEqual(self.db.query(AuditLog).filter_by(action='platform_database_reauth_failed').count(),5)
    def test_retention_action_leaves_current_registration_records(self):
        t=self.pending();confirm_discord(self.db,t,G,A,self.s)
        old=Event(streamer_id=1,event_type='registration_completed',created_at=now()-timedelta(days=31));self.db.add(old);self.db.commit()
        with patch.object(owner_api,'verify_password',return_value=True):
            result=owner_api.purge_expired(SimpleNamespace(password='synthetic'),self.db,self.owner)
        self.assertEqual(result['events_removed'],1);self.assertEqual(self.db.query(Event).count(),1);self.assertEqual(self.db.query(User).count(),1)
    def test_additive_migration(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        engine=create_engine('sqlite://')
        for m in (Streamer,User):m.__table__.create(engine)
        old=import_module('backend.alembic.versions.b36b01f2b391_community_registration')
        new=import_module('backend.alembic.versions.d41a01f2b398_registration_confirmation')
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                old.upgrade();new.upgrade()
                self.assertIn('confirmation_hash',{c['name'] for c in inspect(conn).get_columns('community_registration_sessions')})
                self.assertIn('browser_match',{c['name'] for c in inspect(conn).get_columns('community_registration_events')})
                new.downgrade();self.assertNotIn('browser_match',{c['name'] for c in inspect(conn).get_columns('community_registration_events')})
        engine.dispose()

if __name__=='__main__':unittest.main(verbosity=2)
