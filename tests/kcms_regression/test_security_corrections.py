"""Focused offline tests. No app settings, real DB or network access required."""
import ast
import asyncio
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import unittest
from types import SimpleNamespace
from fastapi import HTTPException, Request
from sqlalchemy import Column, Integer, String, Boolean, DateTime, create_engine, func
from sqlalchemy.orm import declarative_base, Session

ROOT = Path(__file__).resolve().parents[2]
def extract(rel, names, namespace):
    tree = ast.parse((ROOT / rel).read_text(encoding='utf-8-sig'))
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    for n in nodes:
        n.decorator_list = []
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), rel, 'exec'), namespace)
    return namespace

Base = declarative_base()
class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer)
    kick_username = Column(String)
    status = Column(String)
class PointsAccount(Base):
    __tablename__ = 'points_accounts'
    id = Column(Integer, primary_key=True)
    streamer_id = Column(Integer)
    user_id = Column(Integer)
    balance = Column(Integer)
class OwnerSecurityEvent(Base):
    __tablename__ = 'owner_security_events'
    id = Column(Integer, primary_key=True)
    scope = Column(String)
    streamer_id = Column(Integer)
    account_id = Column(Integer)
    successful = Column(Boolean)
    created_at = Column(DateTime(timezone=True))

class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite:///:memory:')
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
    def tearDown(self):
        self.db.close(); self.engine.dispose()
    def test_literal_usernames(self):
        self.db.add_all([User(id=1, streamer_id=1, kick_username='aXb', status='approved'), User(id=2, streamer_id=1, kick_username='a_b', status='approved'), User(id=3, streamer_id=2, kick_username='a_b', status='approved')])
        self.db.add_all([PointsAccount(user_id=1, streamer_id=1, balance=90), PointsAccount(user_id=2, streamer_id=1, balance=10), PointsAccount(user_id=3, streamer_id=2, balance=999)])
        self.db.commit()
        ns = extract('backend/app/services/community_points_service.py', ['get_user_points','get_user_rank'], dict(User=User, PointsAccount=PointsAccount, func=func))
        self.assertEqual(ns['get_user_points'](self.db, 1, 'A_B'),10)
        self.assertIsNone(ns['get_user_points'](self.db, 1, '%'))
        self.assertIsNone(ns['get_user_rank'](self.db, 1, '%'))
        self.assertEqual(ns['get_user_rank'](self.db, 1, 'A_B'),(2,10))
        self.assertEqual(ns['get_user_points'](self.db, 2, 'A_B'),999)
        signup = extract('backend/app/services/kick_command_service.py',['handle_signup'],dict(User=User,func=func))['handle_signup']
        self.assertIn('not registered',signup(self.db,1,'%'))
        self.assertIn('is registered',signup(self.db,1,'A_B'))
    def test_login_throttle_scope_and_expiry(self):
        fn = extract('backend/app/api/auth.py',['enforce_login_throttle'],dict(OwnerSecurityEvent=OwnerSecurityEvent,datetime=datetime,timedelta=timedelta,timezone=timezone,HTTPException=HTTPException))['enforce_login_throttle']
        now = datetime.now(timezone.utc)
        def event(scope='streamer',tenant=1,account=1,success=False,when=now):
            return OwnerSecurityEvent(scope=scope,streamer_id=tenant,account_id=account,successful=success,created_at=when)
        self.db.add_all([event() for _ in range(9)]+[event(scope='platform'),event(tenant=2),event(account=2),event(success=True),event(when=now-timedelta(minutes=6))]); self.db.commit()
        fn(self.db,1,1)
        self.db.add(event());self.db.commit()
        with self.assertRaises(HTTPException) as ctx: fn(self.db,1,1)
        self.assertEqual(ctx.exception.status_code,429)
        fn(self.db,2,1);fn(self.db,1,2)
        for row in self.db.query(OwnerSecurityEvent).all():row.created_at=now-timedelta(minutes=6)
        self.db.commit();fn(self.db,1,1)

class WebhookTests(unittest.IsolatedAsyncioTestCase):
    async def test_streaming_limit(self):
        ns=extract('backend/app/api/kick_webhooks.py',['read_bounded_webhook_body'],dict(Request=Request,HTTPException=HTTPException,MAX_WEBHOOK_BODY_BYTES=8))
        fn=ns['read_bounded_webhook_body']
        class Stream:
            def __init__(self,chunks):self.chunks=chunks;self.read=0
            async def stream(self):
                for chunk in self.chunks:self.read+=1;yield chunk
        self.assertEqual(await fn(Stream([b'ab',b'cdefgh',b''])),b'abcdefgh')
        s=Stream([b'12345678',b'9',b'not consumed'])
        with self.assertRaises(HTTPException) as ctx:await fn(s)
        self.assertEqual(ctx.exception.status_code,413);self.assertEqual(s.read,2)
        with self.assertRaises(HTTPException):await fn(Stream([b'123456789']))

class LogTests(unittest.TestCase):
    def test_sensitive_paths(self):
        cls=extract('backend/app/services/community_registration.py',['RegistrationAccessLogFilter'],dict(logging=logging,PREFIX='/community-registration'))['RegistrationAccessLogFilter']
        for path in ['/community-registration/start?ticket=secret','/kick/integration/callback?code=secret','/platform/kick-bot/callback?state=secret','/dashboard/onboarding/discord/callback?code=secret','/bonus-hunts/overlay/secret','/api/tournaments/overlay/secret?x=secret']:
            with self.subTest(path=path):
                record=logging.LogRecord('uvicorn.access',20,'test',1,'%s %s %s %s %s',('client','GET',path,'HTTP/1.1',200),None)
                self.assertTrue(cls().filter(record));self.assertNotIn('secret',record.getMessage())
        record=logging.LogRecord('uvicorn.access',20,'test',1,'%s %s %s %s %s',('client','GET','/users?limit=10','HTTP/1.1',200),None)
        cls().filter(record);self.assertIn('/users?limit=10',record.getMessage())

class ScopeTests(unittest.TestCase):
    def test_prediction_queries_scoped(self):
        for rel in ['backend/app/api/hunt_predictions.py','discord_bot/hunt_predictions.py']:
            tree=ast.parse((ROOT/rel).read_text(encoding='utf-8-sig'))
            seen=0
            for node in ast.walk(tree):
                if isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and node.func.attr=='filter_by' and isinstance(node.func.value,ast.Call) and any(isinstance(a,ast.Name) and a.id=='HuntPredictionGuess' for a in node.func.value.args):
                    keys={k.arg for k in node.keywords};self.assertIn('streamer_id',keys);seen+=1
            self.assertGreaterEqual(seen,3)
    def test_legacy_overlay_response_headers(self):
        for rel in ['backend/app/api/bonus_hunts.py','backend/app/api/tournaments.py']:
            tree=ast.parse((ROOT/rel).read_text(encoding='utf-8-sig'))
            node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='overlay')
            src=ast.unparse(node)
            self.assertIn('no-store, private',src);self.assertIn('no-referrer',src);self.assertIn('nosniff',src)

if __name__=='__main__':unittest.main(verbosity=2)
