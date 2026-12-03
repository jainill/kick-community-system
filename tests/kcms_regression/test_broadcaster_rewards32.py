import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "backend/app/api/kick_webhooks.py"

class BroadcasterRewardTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "reward_sender_allowed")
        ns = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), ns)
        self.allowed = ns["reward_sender_allowed"]
        self.source = SOURCE.read_text(encoding="utf-8")

    def test_development_broadcaster(self):
        self.assertTrue(self.allowed(12, "12", "development", "development"))
    def test_production_broadcaster_blocked_even_with_development_slug(self):
        self.assertFalse(self.allowed(12, "12", "development", "production"))
    def test_other_tenant_broadcaster_blocked(self):
        self.assertFalse(self.allowed(12, "12", "client", "development"))
    def test_viewer_unchanged(self):
        self.assertTrue(self.allowed(13, "12", "client", "production"))
    def test_unknown_environment_denied(self):
        self.assertFalse(self.allowed(12, "12", "development", "unknown"))
    def test_bot_and_command_guards_preserved(self):
        self.assertLess(self.source.index('if platform_bot and'), self.source.index('if not message.startswith("!") and reward_sender_allowed'))
        self.assertIn('streamer.slug, get_settings().APP_ENV', self.source)

if __name__ == "__main__": unittest.main()
