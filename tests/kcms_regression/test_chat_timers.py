"""Offline Batch 18 timer tests. No database or external services required."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / 'backend/app/services/chat_timer_worker.py'
source = MODULE.read_text(encoding='utf-8-sig')
tree = ast.parse(source)
chosen = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in {'next_due', 'timer_content'}]
assert len(chosen) == 2, 'Missing timer helper functions'
import re
namespace = {'re': re}
exec(compile(ast.Module(body=chosen, type_ignores=[]), str(MODULE), 'exec'), namespace)
next_due = namespace['next_due']
timer_content = namespace['timer_content']

class TimersTests(unittest.TestCase):
    def test_first_seen_does_not_send_immediately(self):
        schedule = {}
        self.assertEqual(next_due(schedule, 1, 5, 100), 400)

    def test_same_interval_keeps_original_due(self):
        schedule = {}
        next_due(schedule, 1, 5, 100)
        self.assertEqual(next_due(schedule, 1, 5, 200), 400)

    def test_changing_interval_resets_due(self):
        schedule = {}
        next_due(schedule, 1, 5, 100)
        self.assertEqual(next_due(schedule, 1, 1, 200), 260)

    def test_distinct_commands_have_distinct_schedules(self):
        schedule = {}
        next_due(schedule, 1, 5, 100)
        next_due(schedule, 2, 1, 130)
        self.assertEqual(schedule[1], (5, 400))
        self.assertEqual(schedule[2], (1, 190))

    def test_member_variables_removed_from_timed_announcements(self):
        self.assertEqual(timer_content('Hi {username}! Points: {points}'), 'Hi ! Points:')
        self.assertEqual(timer_content('   {args} {command}  '), '')

if __name__ == '__main__':
    unittest.main(verbosity=2)
