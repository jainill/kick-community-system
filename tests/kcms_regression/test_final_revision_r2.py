import ast
from pathlib import Path
import unittest
from datetime import timedelta
from types import SimpleNamespace
from backend.app.services.community_registration import TTL
from test_predeployment_consolidated import reg_api
ROOT=Path(__file__).resolve().parents[2]
class RevisionTests(unittest.TestCase):
    def test_origin_fallback_rejects_foreign_and_fetch_metadata(self):
        origin='https://registration.example.test'
        for headers in ({},{'origin':'null'},{'origin':origin},{'referer':origin+'/community-registration/form'}):
            self.assertTrue(reg_api.allowed_form_origin(SimpleNamespace(headers=headers),origin))
        for headers in ({'origin':'https://foreign.test'},{'origin':'null','sec-fetch-site':'cross-site'},{'referer':origin+'.foreign.test/'},{'origin':'null','referer':'https://foreign.test/'}):
            self.assertFalse(reg_api.allowed_form_origin(SimpleNamespace(headers=headers),origin))
    def test_form_proof_bound_to_session(self):
        self.assertNotEqual(reg_api.form_proof('session1'),reg_api.form_proof('session2'))
        self.assertEqual(len(reg_api.form_proof('session1')),64)
        self.assertNotEqual(reg_api.form_proof('session1',False),reg_api.form_proof('session1',True))
    def test_session_duration_and_attempt_window(self):
        self.assertEqual(TTL,timedelta(minutes=30))
        source=(ROOT/'backend/app/services/community_registration.py').read_text()
        self.assertIn('t-timedelta(minutes=15)',source)
        self.assertIn('if count >= 5',source)
        self.assertIn('max_age=1800',(ROOT/'backend/app/api/community_registration.py').read_text())
        self.assertEqual((ROOT/'discord_bot/bot.py').read_text().count('timeout=1800'),1)
    def test_giveaway_success_and_duplicate_skip_transport(self):
        source=(ROOT/'backend/app/api/kick_webhooks.py').read_text()
        node=next(n for n in ast.walk(ast.parse(source)) if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=='giveaway_response')
        first=node.body[0]
        self.assertIsInstance(first,ast.If)
        self.assertIsInstance(first.body[0],ast.Return)
        self.assertEqual({v.value for v in first.test.comparators[0].elts},{'Your giveaway entry has been accepted!','You are already entered in this giveaway.'})
        self.assertIn('send_kcms_chat_reply',ast.unparse(node.body[3]))
    def test_public_site_preserves_overlay_dispatch_and_private_login(self):
        router=(ROOT/'dashboard/src/main.tsx').read_text()
        routes=(ROOT/'dashboard/src/services/dashboardRoutes.ts').read_text()
        self.assertIn('resolveSiteSurface(pathname,search,',router)
        self.assertIn('return <NotFoundPage/>',router)
        self.assertIn('query.has("kcms-overlay") || query.has("overlay")',routes)
        self.assertIn('configuredSurface === "platform" || configuredSurface === "streamer"',routes)
        public=(ROOT/'dashboard/src/components/PublicSite.tsx').read_text()
        self.assertNotIn('/platform/login',public);self.assertIn('to="/streamer/login"',public)
        self.assertIn('VITE_STREAMVOLT_CONTACT_EMAIL',public)
        self.assertIn('mailto:',public)
    def test_owner_ui_keeps_shared_controls(self):
        ui=(ROOT/'dashboard/src/components/OwnerDatabase.tsx').read_text()
        self.assertIn('sv-owner-sort-switch',ui);self.assertIn('role="switch"',ui)
        self.assertIn('toLocaleString',ui);self.assertIn('sv-owner-community-select',ui)
        self.assertIn('ThemedSelect',ui);self.assertIn('ResponsiveTable',ui)
if __name__=='__main__':unittest.main(verbosity=2)
