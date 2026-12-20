"""Focused offline contracts and behavior tests for R3; no credentials or external calls."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from ipaddress import ip_address
from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import SecretStr
ROOT=Path(__file__).resolve().parents[2]
def read(p): return (ROOT/p).read_text(encoding='utf-8-sig')
def extract(p,names,ns):
    nodes=[n for n in ast.parse(read(p)).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in names]
    assert len(nodes)==len(names)
    for n in nodes:
        n.decorator_list=[]
        n.returns=None
        for arg in n.args.args: arg.annotation=None
        n.args.defaults=[]
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),p,'exec'),ns)
    return ns
class IPTests(unittest.TestCase):
    def setUp(self):
        self.ns=extract('backend/app/services/owner_security.py',{'ip_cipher','connection_ip_status','encrypt_connection_ip'},dict(Fernet=Fernet,ip_address=ip_address))
    def test_config_status(self):
        f=self.ns['connection_ip_status']
        self.assertEqual(f(SimpleNamespace(OWNER_LOGIN_IP_ENABLED=False,OWNER_LOGIN_IP_KEY=None)),'disabled')
        self.assertEqual(f(SimpleNamespace(OWNER_LOGIN_IP_ENABLED=True,OWNER_LOGIN_IP_KEY=None)),'configuration_error')
        self.assertEqual(f(SimpleNamespace(OWNER_LOGIN_IP_ENABLED=True,OWNER_LOGIN_IP_KEY=SecretStr('bad'))),'configuration_error')
        self.assertEqual(f(SimpleNamespace(OWNER_LOGIN_IP_ENABLED=True,OWNER_LOGIN_IP_KEY=SecretStr(Fernet.generate_key().decode()))),'configured_unverified')
    def test_application_ignores_forged_header(self):
        settings=SimpleNamespace(OWNER_LOGIN_IP_ENABLED=True,OWNER_LOGIN_IP_KEY=SecretStr(Fernet.generate_key().decode()))
        request=SimpleNamespace(client=SimpleNamespace(host='192.0.2.12'),headers={'X-Forwarded-For':'8.8.8.8','CF-Connecting-IP':'8.8.4.4'})
        value=self.ns['encrypt_connection_ip'](request,settings)
        self.assertEqual(self.ns['ip_cipher'](settings).decrypt(value.encode()).decode(),'192.0.2.12')
        settings.OWNER_LOGIN_IP_ENABLED=False
        self.assertIsNone(self.ns['encrypt_connection_ip'](request,settings))
class BotTests(unittest.IsolatedAsyncioTestCase):
    def setup_fn(self,returned_id='123',stored_id='123',connected=True):
        bot=SimpleNamespace(kick_user_id=stored_id,is_connected=connected,kick_username='old')
        db=MagicMock();db.query.return_value.filter.return_value.with_for_update.return_value.populate_existing.return_value.first.return_value=bot
        token=AsyncMock(return_value=('fake-test-token','123')); identity=AsyncMock(return_value={'kick_user_id':returned_id,'kick_username':'StreamVoltBot'})
        ns=extract('backend/app/api/platform_kick_bot.py',{'refresh_identity'},dict(HTTPException=HTTPException,PlatformKickBot=SimpleNamespace(id=1),get_platform_bot_token=token,get_authenticated_kick_account=identity))
        return ns['refresh_identity'],db,bot
    async def test_same_identity_updates_only_name(self):
        fn,db,bot=self.setup_fn();result=await fn(None,db)
        self.assertEqual(result,{'connected':True,'kick_username':'StreamVoltBot'});self.assertEqual(bot.kick_username,'StreamVoltBot');self.assertEqual(bot.kick_user_id,'123');db.commit.assert_called_once()
    async def test_mismatch_or_reconnection_does_not_update(self):
        for returned,stored,connected in [('999','123',True),('123','999',True),('123','123',False)]:
            fn,db,bot=self.setup_fn(returned,stored,connected)
            with self.assertRaises(HTTPException) as e: await fn(None,db)
            self.assertEqual(e.exception.status_code,409);self.assertEqual(bot.kick_username,'old');db.commit.assert_not_called()
    def test_endpoints_protected(self):
        self.assertIn('def refresh_identity(account: PlatformAccount = Depends(get_current_platform_account)',read('backend/app/api/platform_kick_bot.py'))
        self.assertIn('def get_chat_identity(account: DashboardAccount = Depends(require_owner_or_admin)',read('backend/app/api/live_chat.py'))
class UIContracts(unittest.TestCase):
    def test_actions_accessible_and_scoped(self):
        for name,labels in [('SlotQueuePage',['Edit Slot','Complete','Remove']),('TeamManagementPage',['Permissions','Reset Password'])]:
            text=read('dashboard/src/components/'+name+'.tsx');self.assertIn('sv-compact-actions',text)
            for label in labels:self.assertIn('aria-label="'+label+'"',text);self.assertIn('title="'+label+'"',text)
        css=read('dashboard/src/ui-consistency.css');self.assertIn('.sv-compact-actions > button',css);self.assertIn('flex-wrap:nowrap',css)
    def test_result_and_preset_scope(self):
        css=read('dashboard/src/ui-consistency.css');self.assertIn('.kcms-gw-reel-window:not(.is-rolling) .kcms-gw-reel-line.result',css)
        ob=read('dashboard/src/components/ObsOverlays.tsx');self.assertIn('ob-saved-preset-action',ob);self.assertNotIn('className="kcms-gw-active"',ob)
    def test_pagination_and_legacy_links(self):
        self.assertIn('(total>50||offset>0)',read('dashboard/src/components/GiveawayEngine.tsx'))
        ops=read('dashboard/src/components/PlatformOperations.tsx');self.assertIn('platform:["health","services"]',ops);self.assertIn('navigate(`/platform/settings/${tab}`,{replace:true})',ops);self.assertIn('scope==="settings"&&(tab==="announcements"||tab==="maintenance")',ops)
    def test_identity_read_not_added_to_chat_poll(self):
        text=read('dashboard/src/components/LiveKickChat.tsx');self.assertIn('getLiveChatIdentity().then',text);self.assertIn('}, [canSend]);',text);self.assertIn('Send as StreamVoltBot',text)
        self.assertNotIn('Steamvolt',text)
if __name__=='__main__':unittest.main(verbosity=2)
