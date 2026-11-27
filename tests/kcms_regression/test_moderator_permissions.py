"""Read-only static permissions contract for KCMS operational moderator scope."""
import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] if 'tests' in Path(__file__).parts else Path.cwd()
POLICY = {
    'backend/app/api/giveaways.py': {
        'moderator': ['start_giveaway','get_active_giveaway','get_giveaway_history','end_giveaway','get_giveaway_entries','remove_giveaway_entry','clear_giveaway_entries','pause_giveaway','exclude_giveaway_entry','restore_giveaway_participant','draw_winner','reroll_winner','get_giveaway_draw','get_winner_claims'],
        'owner_admin': ['delete_completed_giveaway','confirm_giveaway_payout','get_discord_notification_channels','queue_discord_giveaway_test','get_giveaway_notification_settings','set_giveaway_notification_settings','get_notification_deliveries','clear_visible_notification_deliveries','retry_failed_notification','override_expired_giveaway_claim'],
    },
    'backend/app/api/bonus_hunts.py': {
        'moderator':['create','add_bonus','update_bonus','open_bonus','reset_bonus','move_bonus','remove_bonus','set_status'],
        'owner_admin':['update_options','archive','history_visibility','clear_finished_history','duplicate_hunt'],
    },
    'backend/app/api/tournaments.py': {
        'moderator':['create','add_player','edit_player','remove_player','change_status','shuffle','move_player','start','result','undo_result'],
        'owner_admin':['change_options','archive','history_visibility','clear_finished_history'],
    }
}
class PermissionsContract(unittest.TestCase):
    def test_guard_mapping(self):
        for file, policy in POLICY.items():
            source=(ROOT/file).read_text(encoding='utf-8-sig')
            tree=ast.parse(source)
            self.assertIn('require_operational_roles = require_roles("owner", "admin", "moderator")',source)
            functions={node.name:ast.get_source_segment(source,node) for node in tree.body if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef))}
            for name in policy['moderator']:
                with self.subTest(file=file,method=name):
                    self.assertIn('Depends(require_operational_roles)',functions[name])
            for name in policy['owner_admin']:
                with self.subTest(file=file,method=name):
                    self.assertIn('Depends(require_owner_or_admin)',functions[name])
    def test_finance_and_account_guards_unchanged(self):
        # Validate actual route dependency declarations, not incidental import text.
        policies = {
            'dashboard_accounts.py': {'*': 'require_owner'},
            'points_shop.py': {'GET': 'read_access', '*': 'require_owner_or_admin'},
            'chat_commands.py': {'GET': 'get_current_dashboard_user', '*': "require_roles('owner', 'moderator')"},
            'onboarding.py': {'/status': 'get_current_dashboard_user', '*': 'require_owner'},
        }
        for filename, policy in policies.items():
            source = (ROOT/'backend/app/api'/filename).read_text(encoding='utf-8-sig')
            tree = ast.parse(source)
            routes = 0
            for node in tree.body:
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for decorator in node.decorator_list:
                    if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                        continue
                    if not isinstance(decorator.func.value, ast.Name) or decorator.func.value.id != 'router':
                        continue
                    method = decorator.func.attr.upper()
                    path = decorator.args[0].value if decorator.args and isinstance(decorator.args[0], ast.Constant) else ''
                    expected = policy.get(path, policy.get(method, policy['*']))
                    deps = [ast.unparse(d.args[0]) for d in node.args.defaults + node.args.kw_defaults
                            if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == 'Depends' and d.args]
                    with self.subTest(file=filename, route=node.name):
                        self.assertIn(expected, deps)
                    routes += 1
            self.assertGreater(routes, 0, filename)
            if filename == 'points_shop.py':
                self.assertIn('read_access = require_roles("owner", "admin", "moderator")', source)

    def test_role_guards_and_tab_access(self):
        from types import SimpleNamespace
        from fastapi import HTTPException
        from backend.app.api.auth_dependencies import require_roles
        from backend.app.api.staff_permissions import enforce_tab_access
        for allowed in [('owner',), ('owner','admin'), ('owner','moderator')]:
            guard = require_roles(*allowed)
            for role in ('owner','admin','moderator'):
                account = SimpleNamespace(role=role, tab_permissions=[])
                with self.subTest(allowed=allowed, role=role):
                    if role in allowed:
                        self.assertIs(guard(account), account)
                    else:
                        with self.assertRaises(HTTPException) as error:
                            guard(account)
                        self.assertEqual(error.exception.status_code, 403)
        moderator = SimpleNamespace(role='moderator', tab_permissions=[])
        with self.assertRaises(HTTPException):
            enforce_tab_access(moderator, '/dashboard/chat-commands')
        moderator.tab_permissions = ['commands']
        enforce_tab_access(moderator, '/dashboard/chat-commands')
        with self.assertRaises(HTTPException):
            enforce_tab_access(moderator, '/dashboard/accounts')
    def test_slot_queue_already_has_moderator_write_access(self):
        text=(ROOT/'backend/app/api/slot_queue.py').read_text(encoding='utf-8-sig')
        self.assertIn('write_access = require_roles("owner", "admin", "moderator")',text)

if __name__=='__main__':
    unittest.main(verbosity=2)
