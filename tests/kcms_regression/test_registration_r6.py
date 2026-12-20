"""Source-backed registration route probes without SQLAlchemy, network or project secrets."""
import ast
import logging
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit
from unittest.mock import Mock

from fastapi.responses import HTMLResponse, RedirectResponse

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / 'backend/app/services/community_registration.py'
API = ROOT / 'backend/app/api/community_registration.py'
PREFIX = '/community-registration'


def extract(path, names, namespace):
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    nodes = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in names:
            node.decorator_list = []
            # Ignore FastAPI dependency defaults, not the implementation body.
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                node.args.defaults = [ast.Constant(None) for _ in node.args.defaults]
            nodes.append(node)
    assert {node.name for node in nodes} == set(names)
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(path), 'exec'), namespace)


class RegistrationR6(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(COMMUNITY_REGISTRATION_BEHIND_API_PROXY=True,
                                        COMMUNITY_REGISTRATION_BOT_CONFIRMATION=True,
                                        DISCORD_CLIENT_ID='fake-app')
        self.row = SimpleNamespace(confirmation_hash='hash')
        self.db = Mock()
        self.ns = dict(PREFIX=PREFIX, COOKIE='kcms_registration', logging=logging,
                       HTMLResponse=HTMLResponse, RedirectResponse=RedirectResponse,
                       Session=object, enabled=lambda:(self.settings,'https://example.test'),
                       session=Mock(return_value=self.row), rotate=Mock(return_value='synthetic-session'),
                       oauth_state=lambda token:'synthetic-state', urlencode=urlencode,
                       RegistrationError=ValueError)
        extract(SERVICE, ['public_prefix','RegistrationAccessLogFilter'], self.ns)
        # Use the actual header literal; only framework/database dependencies are substituted.
        tree=ast.parse(API.read_text())
        assignment=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='HEADERS' for t in n.targets))
        self.ns['HEADERS']=ast.literal_eval(assignment.value)
        extract(API, ['cookie','redirect','start'], self.ns)

    def test_default_direct_and_explicit_proxy(self):
        prefix=self.ns['public_prefix']
        self.assertEqual(prefix(SimpleNamespace()),PREFIX)
        self.assertEqual(prefix(self.settings),'/api'+PREFIX)
        self.settings.COMMUNITY_REGISTRATION_BEHIND_API_PROXY=False
        self.assertEqual(prefix(self.settings),PREFIX)

    def test_private_link_redirect_and_cookie(self):
        response=self.ns['start']('test',self.db)
        self.assertEqual(response.status_code,303)
        self.assertEqual(response.headers['location'],'/api'+PREFIX+'/form')
        self.assertIn('Path=/api'+PREFIX,response.headers['set-cookie'])
        for attribute in ('HttpOnly','Secure','SameSite=lax','Max-Age=1800'):
            self.assertIn(attribute,response.headers['set-cookie'])
        self.assertEqual(response.headers['cache-control'],'no-store')
        self.assertEqual(response.headers['referrer-policy'],'no-referrer')
        self.ns['rotate'].assert_called_once_with(self.row,'bot_form')

    def test_legacy_oauth_redirect_and_cookie_both_modes(self):
        self.row.confirmation_hash=None
        for proxied in (False,True):
            self.settings.COMMUNITY_REGISTRATION_BEHIND_API_PROXY=proxied
            prefix=('/api' if proxied else '')+PREFIX
            response=self.ns['start']('test',self.db)
            parsed=urlsplit(response.headers['location'])
            self.assertEqual(parsed.netloc,'discord.com')
            self.assertEqual(parse_qs(parsed.query)['redirect_uri'],['https://example.test'+prefix+'/callback'])
            self.assertIn('Path='+prefix,response.headers['set-cookie'])

    def test_registration_log_queries_redacted_in_both_modes(self):
        for path in (PREFIX+'/start?ticket=synthetic', '/api'+PREFIX+'/start?ticket=synthetic',
                     '/api'+PREFIX+'/callback?code=synthetic', '/api/dashboard/onboarding/discord/callback?state=synthetic'):
            record=logging.LogRecord('uvicorn.access',20,'test',1,'%s %s %s %s %s',
                                     ('test','GET',path,'HTTP/1.1',303),None)
            self.ns['RegistrationAccessLogFilter']().filter(record)
            self.assertNotIn('synthetic',record.getMessage())

    def test_all_external_links_and_cookie_paths_use_helper(self):
        source=API.read_text()
        self.assertIn("router=APIRouter(prefix=PREFIX",source)
        self.assertIn("origin+public_prefix(s)+'/callback'",source)
        self.assertEqual(source.count("origin+public_prefix(s)+'/callback'"),2)
        self.assertIn("origin+public_prefix(settings)+'/start?ticket='",SERVICE.read_text())
        for fragment in ('{public_prefix(s)}/complete','{public_prefix(s)}/privacy'):
            self.assertIn(fragment,source)
        self.assertEqual(source.count('path=public_prefix(s)'),4)
        self.assertNotIn('path=PREFIX',source)
        self.assertNotIn('confirm_discord(',source)
        self.assertIn('status=finish(',source)

    def test_guild_override_and_stable_discord_identifiers(self):
        tree=ast.parse((ROOT/'backend/app/core/config.py').read_text())
        cls=next(node for node in tree.body if isinstance(node,ast.ClassDef) and node.name=='Settings')
        method=next(node for node in cls.body if isinstance(node,ast.FunctionDef) and node.name=='get_discord_guild_id')
        ns={}
        exec(compile(ast.Module(body=[method],type_ignores=[]),'config','exec'),ns)
        getter=ns['get_discord_guild_id']
        self.assertIsNone(getter(SimpleNamespace(DISCORD_GUILD_ID=None,APP_ENV='production')))
        self.assertEqual(getter(SimpleNamespace(DISCORD_GUILD_ID=234,APP_ENV='production')),234)
        bot=(ROOT/'discord_bot/bot.py').read_text()
        self.assertIn('await self.tree.sync()',bot)
        self.assertIn('if GUILD_ID:',bot)
        self.assertIn('custom_id="kcms:register:open"',bot)
        self.assertIn('Pong! StreamVolt is online.',bot)
        self.assertIn('/streamer/settings/discord?discord_connected=1',(ROOT/'backend/app/api/onboarding.py').read_text())
        self.assertIn('["profile","kick","discord","notifications","backup"]',(ROOT/'dashboard/src/services/dashboardRoutes.ts').read_text())


if __name__=='__main__':
    unittest.main(verbosity=2)
