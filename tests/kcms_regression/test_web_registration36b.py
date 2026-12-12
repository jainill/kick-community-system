import unittest
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlsplit,parse_qs
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from pydantic import SecretStr
from cryptography.fernet import Fernet
from unittest.mock import patch,AsyncMock
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.community_registration import CommunityRegistrationSession,CommunityRegistrationEvent
from backend.app.services.community_registration import issue,session,rotate,finish,verify_identity,RegistrationError,now,digest,cleanup,encrypt_ip,reveal_registration_ip,oauth_state,RegistrationAccessLogFilter

A='100000000000000001'; B='100000000000000002'; G='200000000000000001'; G2='200000000000000002'
ORIGIN='https://register.example.test'

def settings():
    return SimpleNamespace(COMMUNITY_WEB_REGISTRATION_ENABLED=True,COMMUNITY_REGISTRATION_ORIGIN=ORIGIN,COMMUNITY_REGISTRATION_IP_ENABLED=False,COMMUNITY_REGISTRATION_IP_KEY=None,DISCORD_CLIENT_ID='test-client',DISCORD_CLIENT_SECRET=SecretStr('test-secret'),get_discord_bot_token=lambda:'test-bot')

class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        for m in (Streamer,User,CommunityRegistrationSession,CommunityRegistrationEvent):m.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.db.add_all([Streamer(id=1,name='A',slug='a',discord_guild_id=G),Streamer(id=2,name='B',slug='b',discord_guild_id=G2)]);self.db.commit()
        self.s=settings(); self.req=SimpleNamespace(client=SimpleNamespace(host='8.8.8.8'),headers={'x-forwarded-for':'1.1.1.1'})
    def tearDown(self):self.db.close();self.engine.dispose()
    def ticket(self,who=A,guild=G):return parse_qs(urlsplit(issue(self.db,guild,who,self.s)).query)['ticket'][0]
    def verified(self,who=A,guild=G):
        row=session(self.db,self.ticket(who,guild),'issued');token=rotate(row,'verified');self.db.commit();return session(self.db,token,'verified')
    def test_distinct_sessions_and_identity(self):
        a=self.ticket(A);b=self.ticket(B);self.assertNotEqual(a,b)
        row=session(self.db,a,'issued');verify_identity(row,A)
        with self.assertRaises(RegistrationError):verify_identity(row,B)
        self.assertEqual(session(self.db,b,'issued').discord_id,B)
        self.assertNotIn(a,[r.token_hash for r in self.db.query(CommunityRegistrationSession)])
    def test_token_reuse(self):
        t=self.ticket();r=session(self.db,t,'issued');new=rotate(r,'oauth');self.db.commit()
        with self.assertRaises(RegistrationError):session(self.db,t,'issued')
        self.assertNotEqual(new,oauth_state(new));self.assertEqual(session(self.db,new,'oauth').discord_id,A)
    def test_expired(self):
        t=self.ticket();row=session(self.db,t,'issued');row.expires_at=now()-timedelta(seconds=1);self.db.commit()
        with self.assertRaises(RegistrationError):session(self.db,t,'issued')
    def test_duplicate_discord_and_tenant_scope(self):
        self.assertEqual(finish(self.db,self.verified(),'k','r',self.req,self.s),'approved')
        with self.assertRaises(RegistrationError):self.ticket()
        self.assertEqual(finish(self.db,self.verified(A,G2),'k','r',self.req,self.s),'approved')
        self.assertEqual(self.db.query(User).count(),2)
    def test_duplicate_details_review(self):
        finish(self.db,self.verified(),'Player','Rain',self.req,self.s)
        self.assertEqual(finish(self.db,self.verified(B),'player','other',self.req,self.s),'review')
    def test_duplicate_submit_preexisting_session(self):
        r1=self.verified();r2=self.verified();self.assertEqual(finish(self.db,r1,'k','r',self.req,self.s),'approved')
        self.assertEqual(finish(self.db,r2,'other','other',self.req,self.s),'already');self.assertEqual(self.db.query(User).count(),1)
    def test_issue_rate_limit(self):
        for _ in range(5):self.ticket()
        with self.assertRaises(RegistrationError):self.ticket()
        self.assertTrue(self.ticket(B))
    def test_ip_opt_in_and_encryption(self):
        self.assertIsNone(encrypt_ip(self.req,self.s));self.s.COMMUNITY_REGISTRATION_IP_ENABLED=True;self.s.COMMUNITY_REGISTRATION_IP_KEY=SecretStr(Fernet.generate_key().decode())
        cipher=encrypt_ip(self.req,self.s);self.assertNotIn('8.8.8.8',cipher);self.assertEqual(reveal_registration_ip(cipher,self.s),'8.8.8.8')
        self.req.client.host='127.0.0.1';self.assertIsNone(encrypt_ip(self.req,self.s))
    def test_retention(self):
        finish(self.db,self.verified(),'k','r',self.req,self.s);r=self.db.query(CommunityRegistrationEvent).one();r.created_at=now()-timedelta(days=31);self.db.commit();cleanup(self.db)
        self.assertEqual(self.db.query(CommunityRegistrationEvent).count(),1);self.assertEqual(self.db.query(User).count(),1)
    def test_disabled_or_suspended_community(self):
        r=self.verified();self.db.get(Streamer,1).is_active=False;self.db.commit()
        with self.assertRaises(RegistrationError):finish(self.db,r,'k','r',self.req,self.s)
    def test_access_log_redaction(self):
        import logging
        record=logging.LogRecord('uvicorn.access',20,'test',1,'%s %s %s %s %s',('test','GET','/community-registration/callback?code=secret','HTTP/1.1',303),None)
        RegistrationAccessLogFilter().filter(record);self.assertNotIn('secret',record.getMessage())
    def test_identity_mismatch_alert(self):
        from backend.app.services.community_registration import record_identity_mismatch
        t=self.ticket();row=session(self.db,t,'issued');new=rotate(row,'exchanging');self.db.commit()
        record_identity_mismatch(self.db,new)
        event=self.db.query(CommunityRegistrationEvent).one();self.assertEqual(event.event_type,'identity_mismatch');self.assertIsNone(event.user_id);self.assertIsNone(event.encrypted_ip)
        with self.assertRaises(RegistrationError):session(self.db,new,'exchanging')
    def test_additive_migration(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from sqlalchemy import inspect
        engine=create_engine('sqlite://')
        for m in (Streamer,User):m.__table__.create(engine)
        module=import_module('backend.alembic.versions.b36b01f2b391_community_registration')
        with engine.begin() as c:
            with Operations.context(MigrationContext.configure(c)):
                module.upgrade();self.assertIn('community_registration_events',inspect(c).get_table_names());module.downgrade();self.assertNotIn('community_registration_sessions',inspect(c).get_table_names())
        engine.dispose()
    def test_owner_only_route(self):
        from fastapi import FastAPI
        from backend.app.api import owner_control
        from backend.app.database.dependencies import get_db
        app=FastAPI();app.include_router(owner_control.router)
        def db_dep():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        with LocalClient(app) as client:
            res=client.get('/platform/control/streamers/1/registration-security',headers={'Cookie':'dashboard_session=viewer'});self.assertEqual(res.status_code,401)
    def test_web_routes(self):
        from fastapi import FastAPI
        from backend.app.api import community_registration as api
        from backend.app.database.dependencies import get_db
        app=FastAPI();app.include_router(api.router)
        def db_dep():
            with Session(self.engine) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        with patch.object(api,'get_settings',return_value=self.s),patch.object(api,'discord_identity',new_callable=AsyncMock,return_value=A),patch.object(api,'membership',new_callable=AsyncMock):
            with LocalClient(app) as client:
                t=self.ticket();res=client.get('/community-registration/start',params={'ticket':t},follow_redirects=False);self.assertEqual(res.status_code,303);self.assertEqual(res.headers['referrer-policy'],'no-referrer')
                state=parse_qs(urlsplit(res.headers['location']).query)['state'][0]
                self.assertEqual(client.get('/community-registration/callback',params={'code':'test','state':'wrong'}).status_code,400)
                res=client.get('/community-registration/callback',params={'code':'test','state':state},follow_redirects=False);self.assertEqual(res.status_code,303)
                form=client.get('/community-registration/form');self.assertEqual(form.status_code,200);self.assertIn('Rainbet username',form.text);self.assertEqual(form.headers['referrer-policy'],'same-origin')
                self.assertEqual(client.post('/community-registration/complete',data={'kick':'k','rainbet':'r'},headers={'origin':'https://wrong.test'}).status_code,403)
                for origin_headers in ({}, {'origin':'null'}):
                    rejected=client.post('/community-registration/complete',data={'kick':'k','rainbet':'r'},headers=origin_headers)
                    self.assertEqual(rejected.status_code,403)
                    self.assertEqual(rejected.headers['referrer-policy'],'no-referrer')
                proof=__import__('re').search(r'name="form_proof" value="([^"]+)"',form.text).group(1)
                res=client.post('/community-registration/complete',data={'kick':'k','rainbet':'r','form_proof':proof},headers={'origin':ORIGIN});self.assertEqual(res.status_code,200);self.assertIn('successfully',res.text)
                self.assertEqual(client.post('/community-registration/complete',data={'kick':'k','rainbet':'r'},headers={'origin':ORIGIN}).status_code,403)
        self.assertEqual(self.db.query(User).count(),1)


class LocalClient:
    """Minimal ASGI test client: avoids introducing httpx as a dependency."""
    def __init__(self, app): self.app=app;self.cookies={}
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def get(self,path,params=None,follow_redirects=False,headers=None):return self.request('GET',path,params=params,headers=headers)
    def post(self,path,data=None,headers=None):return self.request('POST',path,data=data,headers=headers)
    def request(self,method,path,params=None,data=None,headers=None):
        import asyncio
        from http.cookies import SimpleCookie
        from urllib.parse import urlencode
        h=dict(headers or {})
        if self.cookies and not any(k.lower()=='cookie' for k in h):h['Cookie']='; '.join(k+'='+v for k,v in self.cookies.items())
        body=urlencode(data or {}).encode()
        if method=='POST':h['Content-Type']='application/x-www-form-urlencoded'
        scope={'type':'http','asgi':{'version':'3.0','spec_version':'2.4'},'http_version':'1.1','method':method,'scheme':'https','path':path,'raw_path':path.encode(),'query_string':urlencode(params or {}).encode(),'root_path':'','headers':[(k.lower().encode(),v.encode()) for k,v in h.items()],'client':('8.8.8.8',12345),'server':('register.example.test',443)}
        messages=[];received=False
        async def receive():
            nonlocal received
            if not received:received=True;return {'type':'http.request','body':body,'more_body':False}
            return {'type':'http.disconnect'}
        async def send(m):messages.append(m)
        asyncio.run(self.app(scope,receive,send))
        start=next(m for m in messages if m['type']=='http.response.start')
        for k,v in start['headers']:
            if k==b'set-cookie':
                c=SimpleCookie();c.load(v.decode())
                for name,morsel in c.items():
                    if morsel['max-age']=='0':self.cookies.pop(name,None)
                    else:self.cookies[name]=morsel.value
        return SimpleNamespace(status_code=start['status'],headers={k.decode():v.decode() for k,v in start['headers']},text=b''.join(m.get('body',b'') for m in messages if m['type']=='http.response.body').decode())
