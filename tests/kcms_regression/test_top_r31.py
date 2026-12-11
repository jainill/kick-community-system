"""Offline tests of the actual !top branch and platform-bot error handling."""
import ast
import re
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import aiohttp

ROOT = Path(__file__).resolve().parents[2]

def source(rel):
    return (ROOT / rel).read_text(encoding='utf-8-sig')

def module(nodes, ns):
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), '<source>', 'exec'), ns)
    return ns

class TopTests(unittest.TestCase):
    def render(self, rows):
        tree = ast.parse(source('backend/app/api/kick_webhooks.py'))
        branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If) and ast.unparse(n.test) == "command == '!top'")
        db = object()
        getter = MagicMock(return_value=[(SimpleNamespace(kick_username=name), points) for name, points in rows])
        ns = module(branch.body, {'db': db, 'streamer': SimpleNamespace(id=42), 'get_leaderboard': getter, 'fields': {}})
        getter.assert_called_once_with(db, 42)
        return ns['response'], ns['fields']

    def test_confirmed_format(self):
        response, fields = self.render([('Slayersguy',640),('testkick',500),('dfahhh',20),('Fearthebeardd',0)])
        self.assertEqual(response, 'Top members  1 Slayersguy 640  2 testkick 500  3 dfahhh 20  4 Fearthebeardd 0')
        self.assertEqual(response, 'Top members  ' + fields['leaderboard'])

    def test_ten_entries_order_and_names_preserved(self):
        rows = [(f'Viewer_{i}',100-i) for i in range(9)] + [('Zero_10',0)]
        response, fields = self.render(rows)
        self.assertEqual(fields['leaderboard'], '  '.join(f'{i} {name} {points}' for i,(name,points) in enumerate(rows,1)))
        self.assertTrue(response.endswith('10 Zero_10 0'))
        self.assertLessEqual(len(response),500)

    def test_empty_unchanged(self):
        self.assertEqual(self.render([]), ('The leaderboard is currently empty.', {}))

    def test_custom_template_preserved(self):
        response, fields = self.render([('Viewer_1',12)])
        tree = ast.parse(source('backend/app/services/builtin_chat_commands.py'))
        node = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='render_builtin_response')
        render = module([node], {'TOKEN':re.compile(r'\{([^{}]+)\}')})['render_builtin_response']
        self.assertEqual(render({'response':'Ranks {leaderboard}','name':'!top'},response,'tester','',fields),'Ranks 1 Viewer_1 12')
        self.assertEqual(render({'response':'{response}','name':'!top'},response,'tester','',fields),response)

    def test_preview_matches(self):
        text = source('dashboard/src/components/BuiltinCommandsPanel.tsx')
        self.assertIn('leaderboard: "1 Viewer_02 2400  2 Viewer_03 1500  3 Viewer_01 1250"',text)
        self.assertIn('top: "Top members  " + previewFields.leaderboard',text)

class ErrorTests(unittest.IsolatedAsyncioTestCase):
    def setup_send(self,status,data=None,error=None):
        response=MagicMock(status=status)
        response.json=AsyncMock(return_value=data,side_effect=error)
        request=MagicMock();request.__aenter__=AsyncMock(return_value=response);request.__aexit__=AsyncMock(return_value=False)
        session=MagicMock();session.post.return_value=request
        context=MagicMock();context.__aenter__=AsyncMock(return_value=session);context.__aexit__=AsyncMock(return_value=False)
        tree=ast.parse(source('backend/app/services/kick_chat_service.py'))
        nodes=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.AsyncFunctionDef)) and n.name in {'KickChatRejected','send_kcms_chat_reply'}]
        ns=module(nodes,dict(aiohttp=aiohttp,timed_stage=lambda _:nullcontext(),get_platform_bot_token=AsyncMock(return_value=('fake-token',2)),kick_chat_session=lambda:context,KICK_CHAT_URL='https://api.kick.com/public/v1/chat'))
        return ns,session,response

    async def test_known_code(self):
        ns,session,_=self.setup_send(400,{'data':'MAX_SPECIAL_CHARS_ERROR','message':'fake-token'})
        with self.assertRaises(ns['KickChatRejected']) as result:
            await ns['send_kcms_chat_reply'](None,1,'hello')
        self.assertEqual(result.exception.status,400)
        self.assertEqual(result.exception.code,'MAX_SPECIAL_CHARS_ERROR')
        self.assertIn('MAX_SPECIAL_CHARS_ERROR',str(result.exception))
        self.assertNotIn('fake-token',str(result.exception))
        session.post.assert_called_once()

    async def test_unknown_and_invalid_body_safe(self):
        for data,error in [({'data':'fake-token','message':'private'},None),(['private'],None),(None,ValueError('private')),(None,TimeoutError('private')),(None,aiohttp.ClientError('private'))]:
            ns,session,_=self.setup_send(400,data,error)
            with self.assertRaises(ns['KickChatRejected']) as result:
                await ns['send_kcms_chat_reply'](None,1,'hello')
            self.assertEqual(str(result.exception),'StreamVoltBot message rejected by Kick (HTTP 400).')
            self.assertIsNone(result.exception.code)
            session.post.assert_called_once()

    async def test_success_and_legacy_contract(self):
        for status in (200,201):
            ns,session,_=self.setup_send(status,{'data':{'is_sent':True}})
            self.assertEqual(await ns['send_kcms_chat_reply'](None,1,'hello'),{'data':{'is_sent':True}})
            self.assertEqual(session.post.call_args.kwargs['json'],{'type':'user','broadcaster_user_id':1,'content':'hello'})
            self.assertEqual(ns['KickChatRejected'](429).status,429)
            session.post.assert_called_once()

if __name__=='__main__': unittest.main(verbosity=2)
