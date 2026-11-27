"""Offline KCMS regression checks. No database, network or .env required.

These tests are read-only and do NOT prove complete runtime behavior.
"""
import ast
from copy import deepcopy
from decimal import Decimal, ROUND_DOWN
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = Path(__file__).with_name('api_contract_baseline.json')


def source(rel):
    return (ROOT / rel).read_text(encoding='utf-8-sig')


def parsed(rel):
    return ast.parse(source(rel), filename=rel)


def pure_functions(rel, names, imports):
    """Extract only explicitly named math helpers; avoid importing app or connecting to DB."""
    tree = parsed(rel)
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    found = {n.name for n in nodes}
    if found != set(names):
        raise AssertionError(f'{rel}: missing math helpers {set(names) - found}')
    for node in nodes:
        node.decorator_list = []
    module = ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[]))
    ns = dict(imports)
    exec(compile(module, rel, 'exec'), ns)
    return ns


def route_contract(rel):
    tree = parsed(rel)
    prefix = ''
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'router' for t in node.targets):
            if isinstance(node.value, ast.Call):
                for kw in node.value.keywords:
                    if kw.arg == 'prefix' and isinstance(kw.value, ast.Constant):
                        prefix = str(kw.value.value)
    routes = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if not isinstance(deco, ast.Call) or not isinstance(deco.func, ast.Attribute):
                continue
            if not isinstance(deco.func.value, ast.Name) or deco.func.value.id != 'router':
                continue
            if deco.func.attr.upper() not in ('GET', 'POST', 'PATCH', 'PUT', 'DELETE'):
                continue
            if not deco.args or not isinstance(deco.args[0], ast.Constant):
                continue
            routes.append(f'{deco.func.attr.upper()} {prefix}{deco.args[0].value}')
    return sorted(routes)


class HuntMathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ns = pure_functions('backend/app/api/bonus_hunts.py',
            ('amount', 'stored', 'num', 'legacy_integer', 'store', 'details'),
            {'Decimal': Decimal, 'ROUND_DOWN': ROUND_DOWN, 'deepcopy': deepcopy, 'CENT': Decimal('0.01')})

    def test_stakes_do_not_reduce_balance(self):
        h = SimpleNamespace(id=1,title='Test',status='active',settings={}, starting_balance=100,
            total_bonuses=0,opened_bonuses=0,total_wager=0,total_win=0,current_balance=0,
            notes='',is_public=True,created_at=None,started_at=None,completed_at=None)
        settings={'starting_balance_decimal':'100.00','entries':[
            {'id':'a','slot':'A','bet':'0.20','payout':None},
            {'id':'b','slot':'B','bet':'0.40','payout':None}]}
        self.ns['store'](h,settings)
        result=self.ns['details'](h)
        self.assertEqual(result['current_balance'],100)
        self.assertEqual(result['total_bet'],0.6)
        self.assertEqual(result['opened_bonuses'],0)
        self.assertIsNone(result['profit'])
        self.assertIsNone(result['roi_percent'])
        self.assertIsNone(result['total_cost'])

    def test_decimal_payout_multiplier_average_and_best(self):
        h = SimpleNamespace(id=1,title='Test',status='active',settings={},starting_balance=100,
            total_bonuses=0,opened_bonuses=0,total_wager=0,total_win=0,current_balance=0,
            notes='',is_public=True,created_at=None,started_at=None,completed_at=None)
        settings={'starting_balance_decimal':'100.00','entries':[
            {'id':'a','slot':'A','bet':'0.20','payout':'4.00'},
            {'id':'b','slot':'B','bet':'0.50','payout':'5.00'},
            {'id':'c','slot':'C','bet':'0.10','payout':None}]}
        self.ns['store'](h,settings)
        d=self.ns['details'](h)
        self.assertEqual(d['current_balance'],109)
        self.assertEqual(d['total_payout'],9)
        self.assertEqual(d['entries'][0]['multiplier'],20)
        self.assertEqual(d['average_multiplier'],15)
        self.assertEqual(d['best_win']['slot'],'B')
        self.assertEqual(d['best_multiplier']['slot'],'A')
        self.assertEqual(d['break_even_multiplier'],910)

    def test_zero_payout_counts_as_opened(self):
        h = SimpleNamespace(id=2,title='Test',status='active',settings={},starting_balance=50,
            notes='',is_public=True,created_at=None,started_at=None,completed_at=None)
        h.settings={'entries':[{'id':'a','slot':'A','bet':'0.20','payout':'0.00'}],
            'starting_balance_decimal':'50.00'}
        d=self.ns['details'](h)
        self.assertEqual(d['opened_bonuses'],1)
        self.assertEqual(d['average_multiplier'],0)

    def test_storage_preserves_cents(self):
        self.assertEqual(self.ns['stored'](Decimal('0.20')),'0.20')
        self.assertEqual(self.ns['stored'](Decimal('1.25')),'1.25')


class FakeHTTPException(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)


class TournamentMathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ns=pure_functions('backend/app/api/tournaments.py',('amount','stored','num','award'),
            {'Decimal':Decimal,'HTTPException': FakeHTTPException})

    def test_higher_x_wins_not_higher_raw_payout(self):
        players=[SimpleNamespace(id=11,result_data={'bet':'0.20'}),SimpleNamespace(id=12,result_data={'bet':'2.00'})]
        ns=dict(self.ns)
        ns['players_of']=lambda db,t:players
        func=ns['award']
        # Extracted function resolves globals from its original namespace.
        func.__globals__['players_of']=lambda db,t:players
        match={'a':11,'b':12,'winner':None}
        func(None,None,match,Decimal('4.00'),Decimal('10.00'))
        self.assertEqual(match['winner'],11)
        self.assertEqual(match['multiplier_a'],20)
        self.assertEqual(match['multiplier_b'],5)

    def test_equal_multipliers_rejected(self):
        players=[SimpleNamespace(id=11,result_data={'bet':'0.20'}),SimpleNamespace(id=12,result_data={'bet':'0.40'})]
        self.ns['award'].__globals__['players_of']=lambda db,t:players
        with self.assertRaisesRegex(Exception,'tied'):
            self.ns['award'](None,None,{'a':11,'b':12},Decimal('2.00'),Decimal('4.00'))


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline=json.loads(SNAPSHOT.read_text(encoding='utf-8'))

    def test_existing_routes_not_removed(self):
        for rel,expected in self.baseline['routes'].items():
            with self.subTest(file=rel):
                current=set(route_contract(rel))
                self.assertFalse(set(expected)-current, f'Routes removed: {sorted(set(expected)-current)}')

    def test_existing_dashboard_api_exports_not_removed(self):
        t=source('dashboard/src/services/api.ts')
        exports=set(re.findall(r'export\s+(?:async\s+)?function\s+(\w+)\s*\(',t))
        missing=set(self.baseline['dashboard_api_exports'])-exports
        self.assertFalse(missing, f'Dashboard API functions removed: {sorted(missing)}')

    def test_tenant_lookup_scoped(self):
        text=source('backend/app/api/bonus_hunts.py')
        self.assertIn('streamer_id=streamer_id',text)
        text=source('backend/app/api/tournaments.py')
        self.assertIn('streamer_id=streamer_id',text)
        text=source('backend/app/api/slot_queue.py')
        self.assertIn('streamer_id',text)

    def test_no_new_entries_after_start(self):
        hunts=parsed('backend/app/api/bonus_hunts.py')
        matches=[n for n in hunts.body if isinstance(n,ast.FunctionDef) and n.name=='add_bonus']
        self.assertEqual(len(matches),1)
        self.assertIn("h.status != 'planned'",ast.unparse(matches[0]))
        tournaments=parsed('backend/app/api/tournaments.py')
        matches=[n for n in tournaments.body if isinstance(n,ast.FunctionDef) and n.name=='add_player']
        self.assertEqual(len(matches),1)
        self.assertIn("t.status != 'draft'",ast.unparse(matches[0]))

    def test_source_compiles_without_execution(self):
        files=self.baseline['python_files']
        for rel in files:
            with self.subTest(file=rel):
                compile(source(rel),rel,'exec')


if __name__=='__main__':
    unittest.main(verbosity=2)
