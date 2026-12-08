import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.dialects import postgresql
from pydantic import ValidationError
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.system_setting import SystemSetting
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.services.economy_rewards import (EconomyRules, award_chat, save_rules, load_rules, day_start, lock_account)

class RewardTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        for model in (Streamer, User, SystemSetting, PointsAccount, PointsTransaction):
            model.__table__.create(self.engine)
        self.db = Session(self.engine)
        self.db.add_all([Streamer(id=1,name='A',slug='a',is_active=True),Streamer(id=2,name='B',slug='b',is_active=True),Streamer(id=3,name='C',slug='c',is_active=False)])
        self.db.add_all([User(id=i, streamer_id=t, discord_id=str(i), kick_username=name, kick_user_id=ki, status=st) for i,t,name,ki,st in [(1,1,'alpha','101','approved'),(2,1,'review','102','review'),(3,2,'alpha','101','approved'),(4,1,'beta',None,'approved'),(5,3,'alpha','101','approved')]])
        self.db.add(PointsAccount(streamer_id=1,user_id=1,balance=50,lifetime_earned=50,lifetime_spent=0))
        self.db.commit()
        self.now = datetime(2026,12,3,12,0,tzinfo=timezone.utc)
        self.sender = {'username':'alpha','user_id':101}
    def tearDown(self): self.db.close(); self.engine.dispose()
    def config(self, tenant=1, **kw):
        rules=EconomyRules(**kw); save_rules(self.db,tenant,rules); self.db.commit(); return rules
    def award(self, event='a', offset=0, tenant=1, sender=None, content='hello'):
        out=award_chat(self.db,tenant,sender or self.sender,content,event,self.now+timedelta(seconds=offset))
        if out: self.db.commit()
        else: self.db.rollback()
        return out
    def balance(self, tenant=1, user=1):
        p=self.db.query(PointsAccount).filter_by(streamer_id=tenant,user_id=user).first(); return p.balance if p else 0
    def test_default_disabled(self): self.assertEqual(self.award(),{}); self.assertEqual(self.balance(),50); self.assertEqual(self.db.query(PointsTransaction).count(),0)
    def test_chat_and_daily(self):
        self.config(chat_enabled=True,chat_points=3,daily_enabled=True,daily_points=5)
        self.assertEqual(self.award(),{'chat':3,'daily':5}); self.assertEqual(self.balance(),58)
        self.assertEqual(self.db.query(PointsTransaction).count(),2)
    def test_replay(self):
        self.config(chat_enabled=True,chat_points=4,chat_interval_seconds=1)
        self.award(); self.assertEqual(self.award(offset=90),{}); self.assertEqual(self.balance(),54)
    def test_interval_boundary(self):
        self.config(chat_enabled=True,chat_points=2,chat_interval_seconds=60)
        self.award(); self.assertEqual(self.award('b',59),{}); self.assertEqual(self.award('c',60),{'chat':2})
    def test_daily_reset(self):
        self.config(daily_enabled=True,daily_points=10,reset_hour_utc=13)
        self.assertEqual(self.award(),{'daily':10}); self.assertEqual(self.award('b',3599),{}); self.assertEqual(self.award('c',3600),{'daily':10})
    def test_daily_cap(self):
        self.config(chat_enabled=True,chat_points=3,chat_interval_seconds=1,daily_enabled=True,daily_points=5,daily_cap=8)
        self.award(); self.assertEqual(self.award('b',60),{}); self.assertEqual(self.balance(),58)
    def test_cap_no_partial(self):
        self.config(chat_enabled=True,chat_points=5,daily_cap=4)
        self.assertEqual(self.award(),{}); self.assertEqual(self.balance(),50)
    def test_tenant(self):
        self.config(chat_enabled=True,chat_points=2); self.assertEqual(self.award(tenant=2),{}); self.assertEqual(self.balance(2,3),0)
        self.config(2,chat_enabled=True,chat_points=9); self.assertEqual(self.award(tenant=2),{'chat':9}); self.assertEqual(self.balance(),50)
    def test_review_and_unknown(self):
        self.config(chat_enabled=True,chat_points=2)
        for name,uid in [('review',102),('unknown',999),('a%',101)]: self.assertEqual(self.award(sender={'username':name,'user_id':uid}),{})
    def test_wrong_linked_id(self):
        self.config(chat_enabled=True,chat_points=2); self.assertEqual(self.award(sender={'username':'alpha','user_id':999}),{})
        self.assertEqual(self.award(sender={'username':'beta','user_id':101}),{})
    def test_unlinked_registered(self):
        self.config(chat_enabled=True,chat_points=2); self.assertEqual(self.award(sender={'username':'BETA','user_id':999}),{'chat':2}); self.assertEqual(self.balance(1,4),2)
    def test_command_and_empty(self):
        self.config(chat_enabled=True,chat_points=2)
        for content in ['!points','  !custom',' ','']: self.assertEqual(self.award(content=content),{})
    def test_suspended(self): self.config(3,chat_enabled=True,chat_points=2); self.assertEqual(self.award(tenant=3),{})
    def test_retired_fields_rejected(self):
        for values in ({'event_enabled':True},{'xp_per_point':1},{'xp_per_level':10}):
            with self.assertRaises(ValidationError): EconomyRules(**values)
    def test_legacy_settings_preserve_automatic_rewards(self):
        self.config(chat_enabled=True,chat_points=4,daily_cap=8,reset_hour_utc=13)
        row=self.db.query(SystemSetting).filter_by(streamer_id=1).one()
        row.value={**row.value,'event_enabled':True,'xp_per_point':3,'xp_per_level':10}; self.db.commit()
        rules=load_rules(self.db,1)
        self.assertEqual(rules.chat_points,4); self.assertEqual(rules.daily_cap,8); self.assertEqual(rules.reset_hour_utc,13)
        self.assertNotIn('xp_per_point',rules.model_dump()); self.assertNotIn('event_enabled',rules.model_dump())
        self.assertEqual(self.award(),{'chat':4}); self.assertEqual(self.balance(),54)
        self.assertIsNone(self.db.query(PointsTransaction).one().reference_type)
    def test_historical_event_and_xp_ledger_preserved(self):
        self.db.add(PointsTransaction(streamer_id=1,user_id=1,amount=7,transaction_type='reward_event',description='historical',idempotency_key='old',reference_type='reward_xp',reference_id='14',created_at=self.now)); self.db.commit()
        self.config(chat_enabled=True,chat_points=4); self.award()
        old=self.db.query(PointsTransaction).filter_by(idempotency_key='old').one()
        self.assertEqual((old.amount,old.reference_id),(7,'14')); self.assertEqual(self.balance(),54)
    def test_retired_routes_removed(self):
        source=(Path(__file__).resolve().parents[2]/'backend/app/api/points_shop.py').read_text(encoding='utf-8-sig')
        self.assertNotIn('/economy/event-reward',source); self.assertNotIn('/economy/members/',source)
    def test_overflow(self):
        self.config(chat_enabled=True,chat_points=4); account=lock_account(self.db,1,1); account.balance=2147483646; self.db.commit(); self.assertEqual(self.award(),{}); self.assertEqual(self.balance(),2147483646)
    def test_invalid_settings(self):
        for kw in [{'chat_points':-1},{'chat_interval_seconds':0},{'daily_cap':1.5},{'reset_hour_utc':24},{'extra':1},{'chat_enabled':'true'}]:
            with self.assertRaises(ValidationError): EconomyRules(**kw)
    def test_persistence_and_invalid_stored(self):
        self.config(chat_enabled=True,chat_points=5); self.assertTrue(load_rules(self.db,1).chat_enabled)
        row=self.db.query(SystemSetting).filter_by(streamer_id=1).one(); row.value={'chat_enabled':'bad'}; self.db.commit(); self.assertFalse(load_rules(self.db,1).chat_enabled)
    def test_rollback(self):
        self.config(chat_enabled=True,chat_points=5); award_chat(self.db,1,self.sender,'hello','a',self.now); self.db.rollback(); self.assertEqual(self.balance(),50); self.assertEqual(self.db.query(PointsTransaction).count(),0)
    def test_day_boundary(self): self.assertEqual(day_start(self.now,13),datetime(2026,12,2,13,tzinfo=timezone.utc))
    def test_new_route_permissions(self):
        import ast
        root=Path(__file__).resolve().parents[2]
        source=(root/'backend/app/api/points_shop.py').read_text(encoding='utf-8-sig')
        tree=ast.parse(source)
        for name,guard in [('economy_settings','read_access'),('update_economy','require_owner_or_admin')]:
            fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
            self.assertIn('Depends('+guard+')',ast.get_source_segment(source,fn))
            self.assertIn('account.streamer_id',ast.get_source_segment(source,fn))
    def test_webhook_guard_and_timing(self):
        from backend.app.services.performance_timing import timed_stage
        with timed_stage('economy_rewards'): pass
        root=Path(__file__).resolve().parents[2]
        source=(root/'backend/app/api/kick_webhooks.py').read_text(encoding='utf-8-sig')
        self.assertLess(source.index('platform_bot and'),source.index('awards = award_chat('))
        self.assertLess(source.index('if not claim_chat_event('),source.index('await process_chat_message('))
        self.assertIn('savepoint.rollback()',source)
    def test_postgres_sql(self):
        from sqlalchemy.dialects.postgresql import insert
        stmt=insert(PointsAccount.__table__).values(streamer_id=1,user_id=1,balance=0,lifetime_earned=0,lifetime_spent=0).on_conflict_do_nothing(index_elements=['streamer_id','user_id'])
        self.assertIn('ON CONFLICT (streamer_id, user_id) DO NOTHING',str(stmt.compile(dialect=postgresql.dialect())))
        query=self.db.query(PointsAccount).filter_by(streamer_id=1,user_id=1).with_for_update().statement
        self.assertIn('FOR UPDATE',str(query.compile(dialect=postgresql.dialect())))
if __name__=='__main__': unittest.main()
