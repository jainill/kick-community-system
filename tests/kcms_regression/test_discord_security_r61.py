"""Source-backed role and error handling tests, no Discord/SQL credentials or network."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase, main
from unittest.mock import Mock, MagicMock, AsyncMock, patch
from ipaddress import ip_address
from cryptography.fernet import Fernet
from pydantic import SecretStr

ROOT=Path(__file__).resolve().parents[2]


def extract(path,names,namespace):
    tree=ast.parse((ROOT/path).read_text())
    out=[]
    for node in tree.body:
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in names:
            node.decorator_list=[]
            node.returns=None
            for arg in node.args.args: arg.annotation=None
            out.append(node)
    assert len(out)==len(names)
    exec(compile(ast.fix_missing_locations(ast.Module(body=out,type_ignores=[])),path,"exec"),namespace)
    return namespace


class Member(SimpleNamespace):
    pass


class CheckFailure(Exception):
    pass


class HTTPException(Exception):
    pass


class DiscordTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.db=MagicMock()
        self.session=MagicMock()
        self.session.return_value.__enter__.return_value=self.db
        self.user=SimpleNamespace(role="viewer")
        self.db.query.return_value.filter.return_value.first.return_value=self.user
        self.streamer=Mock(return_value=SimpleNamespace(id=12))
        self.namespace=extract("discord_bot/commands/admin.py",
            {"is_native_guild_owner","community_permission","is_community_owner","is_community_admin","is_community_moderator"},
            dict(discord=SimpleNamespace(Member=Member,Interaction=object),app_commands=SimpleNamespace(check=lambda f:f,CheckFailure=CheckFailure),
                 SessionLocal=self.session,get_current_streamer=self.streamer,
                 User=SimpleNamespace(streamer_id=Mock(),discord_id=Mock(),status=Mock()),
                 settings=SimpleNamespace(COMMUNITY_OWNER_ROLE_ID=None,COMMUNITY_ADMIN_ROLE_ID=8,COMMUNITY_MODERATOR_ROLE_ID=7)))
        guild=SimpleNamespace(id=1,owner_id=33)
        self.i=SimpleNamespace(guild=guild,guild_id=1,user=Member(id=33,guild=guild,roles=[],guild_permissions=SimpleNamespace(administrator=True)))

    async def test_native_owner_without_database_role_only_connected(self):
        for f in ("is_community_owner","is_community_admin","is_community_moderator"):
            self.assertTrue(await self.namespace[f]()(self.i))
        self.db.query.assert_not_called()
        self.db.commit.assert_not_called()
        self.streamer.return_value=None
        with self.assertRaises(CheckFailure):
            await self.namespace["is_community_admin"]()(self.i)
        self.streamer.return_value=SimpleNamespace(id=12)
        self.i.guild_id=2
        with self.assertRaises(CheckFailure):
            await self.namespace["is_community_admin"]()(self.i)

    async def test_no_generic_admin_bypass_and_existing_roles(self):
        self.i.user.id=99
        with self.assertRaises(CheckFailure):
            await self.namespace["is_community_admin"]()(self.i)
        self.i.user.roles=[SimpleNamespace(id=8)]
        self.assertTrue(await self.namespace["is_community_admin"]()(self.i))
        with self.assertRaises(CheckFailure):
            await self.namespace["is_community_owner"]()(self.i)
        self.i.user.roles=[]
        self.user.role="owner"
        self.assertTrue(await self.namespace["is_community_owner"]()(self.i))
        self.streamer.return_value=None
        self.i.user.roles=[SimpleNamespace(id=8)]
        with self.assertRaises(CheckFailure):
            await self.namespace["is_community_admin"]()(self.i)

    async def test_check_failure_private_and_safe_unexpected_error(self):
        ns=extract("discord_bot/bot.py",{"on_command_error"},dict(
            app_commands=SimpleNamespace(CheckFailure=CheckFailure),
            discord=SimpleNamespace(HTTPException=HTTPException)))
        i=SimpleNamespace(response=SimpleNamespace(is_done=Mock(return_value=False),send_message=AsyncMock()),
                          followup=SimpleNamespace(send=AsyncMock()))
        await ns["on_command_error"](i,CheckFailure("You need Admin or Owner permissions."))
        i.response.send_message.assert_awaited_once_with("You need Admin or Owner permissions.",ephemeral=True)
        i.response.is_done.return_value=True
        await ns["on_command_error"](i,RuntimeError("SECRET"))
        self.assertTrue(i.followup.send.call_args.kwargs["ephemeral"])
        self.assertNotIn("SECRET",str(i.followup.send.call_args))
        self.assertIn("is_native_guild_owner(interaction)\n            or has_discord_owner_role",(ROOT/"discord_bot/commands/admin.py").read_text())


class PrivacyTests(TestCase):
    def test_production_login_ip_only_public_and_no_forwarding_headers(self):
        ns=extract("backend/app/services/owner_security.py",{"ip_cipher","encrypt_connection_ip"},
                   dict(Fernet=Fernet,ip_address=ip_address))
        s=SimpleNamespace(APP_ENV="production",OWNER_LOGIN_IP_ENABLED=True,
                          OWNER_LOGIN_IP_KEY=SecretStr(Fernet.generate_key().decode()))
        req=SimpleNamespace(client=SimpleNamespace(host="8.8.8.8"),headers={"X-Forwarded-For":"1.1.1.1"})
        enc=ns["encrypt_connection_ip"](req,s)
        self.assertEqual(ns["ip_cipher"](s).decrypt(enc.encode()).decode(),"8.8.8.8")
        for host in ("127.0.0.1","10.0.0.1","::1","192.0.2.1","224.0.0.1","garbage"):
            req.client.host=host
            self.assertIsNone(ns["encrypt_connection_ip"](req,s))
        # Preserve earlier development/synthetic test behavior.
        req.client.host="192.0.2.1";s.APP_ENV="development"
        self.assertIsNotNone(ns["encrypt_connection_ip"](req,s))

    def test_owner_email_subject_and_failure_nonfatal(self):
        import sys
        sys.path.insert(0,str(ROOT))
        from backend.app.services import owner_email
        with patch.object(owner_email,"deliver") as deliver:
            owner_email.notify_owner_login(SimpleNamespace())
            self.assertEqual(deliver.call_args.args[1],"StreamVolt owner sign-in")
            self.assertIn("trusted StreamVolt console",deliver.call_args.args[2])
        with patch.object(owner_email,"deliver",side_effect=OSError):
            owner_email.notify_owner_login(SimpleNamespace())

    def test_privacy_and_branding(self):
        source=(ROOT/"backend/app/api/community_registration.py").read_text()
        for s in ("Proxycheck.io","Monitoring does not block registration","30-day","kcms.work@gmail.com",
                  "Public connection IP may be recorded in encrypted form."):
            self.assertIn(s,source)
        self.assertNotIn('type="checkbox"',source)
        self.assertIn("StreamVolt owner sign-in",(ROOT/"backend/app/services/owner_email.py").read_text())
        self.assertIn("StreamVolt security digest",(ROOT/"backend/app/services/owner_security_digest.py").read_text())


if __name__=="__main__":
    main(verbosity=2)
