"""Actual ASGI registration route + SQLite and browser-cookie-path regression, no external calls."""
import re
import unittest
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch, AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

# This fixture imports application routers with fake environment and a patched SQLite engine.
import test_predeployment_consolidated as fixture
from test_predeployment_consolidated import reg_api, get_db, A, B, G, ORIGIN, Pending, Event, User
from backend.app.services.community_registration import issue, RegistrationError, COOKIE


class StripApiPrefix:
    """Mimic the actual Nginx proxy_pass / behavior before FastAPI sees the path."""
    def __init__(self, app):
        self.app=app

    async def __call__(self, scope, receive, send):
        if scope['type']=='http':
            scope=dict(scope)
            if not scope['path'].startswith('/api/'):
                raise AssertionError('Public navigation escaped the /api proxy')
            scope['path']=scope['path'][4:]
            scope['raw_path']=scope['raw_path'][4:]
        await self.app(scope, receive, send)


class ProxyRegistrationTests(unittest.TestCase):
    setUp=fixture.ConsolidatedTests.setUp
    tearDown=fixture.ConsolidatedTests.tearDown

    def app(self, proxied):
        self.s.COMMUNITY_REGISTRATION_BEHIND_API_PROXY=proxied
        app=FastAPI()
        app.include_router(reg_api.router)

        def db_dep():
            with Session(self.engine,autoflush=False) as db:
                yield db
        app.dependency_overrides[get_db]=db_dep
        return StripApiPrefix(app) if proxied else app

    def open_form(self, client, who=A):
        link=issue(self.db,G,who,self.s)
        prefix='/api/community-registration' if self.s.COMMUNITY_REGISTRATION_BEHIND_API_PROXY else '/community-registration'
        self.assertEqual(urlsplit(link).path,prefix+'/start')
        start=client.get(link,follow_redirects=False)
        self.assertEqual(start.status_code,303)
        self.assertEqual(start.headers['location'],prefix+'/form')
        self.assertEqual(start.headers['cache-control'],'no-store')
        self.assertIn('Path='+prefix,start.headers['set-cookie'])
        self.assertIn('HttpOnly',start.headers['set-cookie'])
        self.assertIn('Secure',start.headers['set-cookie'])
        form=client.get(start.headers['location'])
        self.assertEqual(form.status_code,200)
        self.assertIn('action="'+prefix+'/complete"',form.text)
        self.assertIn('href="'+prefix+'/privacy"',form.text)
        self.assertEqual(form.text.count('type="submit"'),1)
        self.assertEqual(client.get(prefix+'/privacy').status_code,200)
        proof=re.search(r'name="form_proof" value="([^"]+)"',form.text).group(1)
        return link,prefix,proof

    def test_proxy_one_submit_duplicate_replay_and_cookie_deletion(self):
        app=self.app(True)
        member={'user':{'id':A,'username':'synthetic'},'joined_at':'2026-12-01T00:00:00+00:00'}
        with patch.object(reg_api,'get_settings',return_value=self.s), patch.object(reg_api,'membership',new_callable=AsyncMock,return_value=member) as membership, patch.object(reg_api,'discord_identity',new_callable=AsyncMock) as oauth:
            with TestClient(app,base_url=ORIGIN,follow_redirects=False) as client:
                link,prefix,proof=self.open_form(client)
                self.assertEqual(self.db.query(User).count(),0)
                payload={'kick':'synthetic','rainbet':'test','form_proof':proof}
                self.assertEqual(client.post(prefix+'/complete',data=payload,headers={'origin':'https://wrong.example'}).status_code,403)
                result=client.post(prefix+'/complete',data=payload,headers={'origin':ORIGIN})
                self.assertEqual(result.status_code,200)
                self.assertIn('completed successfully',result.text)
                self.assertIn('Path='+prefix,result.headers['set-cookie'])
                self.assertNotIn(COOKIE,client.cookies)
                self.assertEqual(self.db.query(User).count(),1)
                self.assertEqual(self.db.query(Pending).one().stage,'consumed')
                self.assertIsNone(self.db.query(Event).one().browser_match)
                membership.assert_awaited_once_with(self.s,G,A)
                oauth.assert_not_awaited()
                self.assertEqual(client.get(link).status_code,400)
                self.assertEqual(client.post(prefix+'/complete',data=payload,headers={'origin':ORIGIN}).status_code,403)
                with self.assertRaises(RegistrationError):
                    issue(self.db,G,A,self.s)
                self.db.rollback()
                _,prefix,proof=self.open_form(client,B)
                membership.return_value={'user':{'id':B,'username':'second'}}
                result=client.post(prefix+'/complete',data={'kick':'synthetic','rainbet':'different','form_proof':proof},headers={'origin':ORIGIN})
                self.assertIn('admin review',result.text)
                self.assertEqual(self.db.query(User).count(),2)

    def test_direct_backend_mode_still_completes(self):
        app=self.app(False)
        with patch.object(reg_api,'get_settings',return_value=self.s), patch.object(reg_api,'membership',new_callable=AsyncMock,return_value={'user':{'id':A}}):
            with TestClient(app,base_url=ORIGIN,follow_redirects=False) as client:
                _,prefix,proof=self.open_form(client)
                response=client.post(prefix+'/complete',data={'kick':'demo','rainbet':'test','form_proof':proof},headers={'origin':ORIGIN})
                self.assertIn('completed successfully',response.text)

    def test_legacy_oauth_callback_uses_proxy_prefix(self):
        app=self.app(True)
        self.s.COMMUNITY_REGISTRATION_BOT_CONFIRMATION=False
        with patch.object(reg_api,'get_settings',return_value=self.s),patch.object(reg_api,'membership',new_callable=AsyncMock,return_value={'user':{'id':A}}),patch.object(reg_api,'discord_identity',new_callable=AsyncMock,return_value=A):
            with TestClient(app,base_url=ORIGIN,follow_redirects=False) as client:
                response=client.get(issue(self.db,G,A,self.s))
                self.assertEqual(response.status_code,303)
                query=parse_qs(urlsplit(response.headers['location']).query)
                self.assertEqual(query['redirect_uri'],[ORIGIN+'/api/community-registration/callback'])
                callback=client.get('/api/community-registration/callback',params={'code':'synthetic','state':query['state'][0]})
                self.assertEqual(callback.status_code,303)
                self.assertEqual(callback.headers['location'],'/api/community-registration/form')
                self.assertEqual(client.get(callback.headers['location']).status_code,200)


if __name__=='__main__':
    unittest.main(verbosity=2)
