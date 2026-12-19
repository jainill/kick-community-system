"""Offline verification of the narrow R3.2 contract. No app/DB/network imports."""
import ast
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
import unittest

ROOT = Path(__file__).resolve().parents[2]

def read(name):
    return (ROOT / name).read_text(encoding="utf-8-sig")

class HTTPException(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        super().__init__(detail)

class CompletionTests(unittest.TestCase):
    def test_streamer_callback_configuration_accepts_direct_and_proxy_paths(self):
        tree=ast.parse(read("backend/app/api/kick_integration.py"))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="_check_configuration")
        settings=SimpleNamespace(KICK_CLIENT_ID="placeholder",KICK_CLIENT_SECRET="placeholder",
             KICK_TOKEN_ENCRYPTION_KEY="placeholder",KICK_REDIRECT_URI="")
        namespace={"get_settings":lambda:settings,"urlsplit":urlsplit,"HTTPException":HTTPException}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"<callback-validation>","exec"),namespace)
        validate=namespace["_check_configuration"]
        for url in ("http://localhost:8000/kick/integration/callback",
                    "https://streamvolt.dpdns.org/api/kick/integration/callback",
                    "https://example.test/kick/integration/callback"):
            settings.KICK_REDIRECT_URI=url
            self.assertIs(validate(),settings)
        for url in ("https://example.test/api/wrong","https://example.test/api/api/kick/integration/callback",
                    "http://example.test/api/kick/integration/callback","ftp://example.test/kick/integration/callback"):
            settings.KICK_REDIRECT_URI=url
            with self.assertRaises(HTTPException): validate()

    def test_both_oauth_success_returns_are_private_dashboard_routes(self):
        for file, path in [("kick_integration.py","/streamer/settings/kick"),("platform_kick_bot.py","/platform/settings/kick-bot")]:
            tree=ast.parse(read("backend/app/api/"+file))
            callback=next(n for n in tree.body if isinstance(n,ast.AsyncFunctionDef) and n.name=="callback")
            ret=next(n for n in ast.walk(callback) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=="RedirectResponse")
            url=ret.args[0] if ret.args else next(k.value for k in ret.keywords if k.arg=="url")
            self.assertTrue(isinstance(url,ast.JoinedStr))
            self.assertEqual(url.values[-1].value,path)
            self.assertEqual(next(k.value.value for k in ret.keywords if k.arg=="status_code"),303)

    def test_platform_bot_routes_keep_platform_auth(self):
        tree=ast.parse(read("backend/app/api/platform_kick_bot.py"))
        endpoints={}
        for n in tree.body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
                for d in n.decorator_list:
                    if isinstance(d,ast.Call) and isinstance(d.func,ast.Attribute) and isinstance(d.func.value,ast.Name) and d.func.value.id=="router":
                        endpoints[d.args[0].value]=n
        self.assertEqual(set(endpoints),{"/status","/authorize","/callback","/refresh-identity","/disconnect","/test-send/{streamer_id}"})
        for n in endpoints.values():
            self.assertIn("Depends(get_current_platform_account)",ast.unparse(n.args))

    def test_panel_uses_existing_endpoints_and_confirmations(self):
        panel=read("dashboard/src/components/PlatformKickBot.tsx")
        for path in ("/status","/authorize","/refresh-identity","/disconnect","/test-send/"):
            self.assertIn("/platform/kick-bot"+path,panel)
        self.assertIn("uiConfirm(",panel)
        self.assertIn("kickBotAuthorizationUrl(",panel)
        self.assertIn("locked.current",panel)
        self.assertNotIn("access_token",panel)
        self.assertNotIn("refresh_token",panel)
        ops=read("dashboard/src/components/PlatformOperations.tsx")
        self.assertIn('scope==="settings"&&tab==="kick-bot"',ops)
        self.assertIn('tab==="kick-bot"?null',ops)

    def test_public_contact_uses_authorized_default_and_mailto(self):
        site=read("dashboard/src/components/PublicSite.tsx")
        self.assertIn(':"kcms.work@gmail.com"',site)
        self.assertIn("VITE_STREAMVOLT_CONTACT_EMAIL",site)
        self.assertIn("mailto:",site)
        self.assertNotIn("/platform/login",site)
        self.assertIn('to="/streamer/login"',site)

    def test_context_index_and_reference_files_exist(self):
        context=ROOT/"context"
        self.assertEqual(len(list(context.glob("*.md"))),26)
        for prefix in range(25):
            self.assertEqual(len(list(context.glob(f"{prefix:02d}-*.md"))),1)
        self.assertIn("context/README.md",read("AGENTS.md"))
        self.assertIn("POST /platform/kick-bot/authorize",read("context/20-api-reference.md"))
        self.assertIn("platform_kick_bots",read("context/22-database-reference.md"))
        self.assertIn("KICK_BOT_REDIRECT_URI",read("context/24-configuration-reference.md"))

if __name__=="__main__":
    unittest.main(verbosity=2)
