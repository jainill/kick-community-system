"""Execute the notification worker body with a fictional Discord bot and SQLite.
No application engine, credentials, network calls or Discord installation required.
"""
import ast
import asyncio
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sqlalchemy import create_engine, or_
from sqlalchemy.orm import sessionmaker
from backend.app.models.streamer import Streamer
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.services.shop_notifications import batch_due_rewards, current_destination, POINTS, PURCHASE, STAGE, DEFAULTS

ROOT = Path(__file__).resolve().parents[2]
class FakeLoop:
    def __init__(self, function, seconds):
        self.function, self.seconds = function, seconds
    def before_loop(self, callback): return callback
    def is_running(self): return False
    def start(self): pass
    def change_interval(self, *, seconds): self.seconds = seconds

class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        for model in (Streamer, DiscordNotification, NotificationDelivery):
            model.__table__.create(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False)
        with self.Session() as db:
            db.add(Streamer(id=1,name='Fictional',slug='fictional',discord_guild_id='101',is_active=True))
            db.commit()
        self.channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=999)))
        self.bot = SimpleNamespace(get_guild=lambda gid: SimpleNamespace(get_channel=lambda cid: self.channel))
        def loop(*, seconds):
            def decorate(fn):
                self.loop = FakeLoop(fn, seconds)
                return self.loop
            return decorate
        self.ns = dict(datetime=datetime,timedelta=timedelta,timezone=timezone,logger=logging.getLogger('performance-test'),
            discord=SimpleNamespace(Client=object,AllowedMentions=SimpleNamespace(none=lambda:None)),
            tasks=SimpleNamespace(loop=loop),SessionLocal=self.Session,NotificationDelivery=NotificationDelivery,
            Streamer=Streamer,or_=or_,batch_due_rewards=batch_due_rewards,current_destination=current_destination,
            POINTS=POINTS,PURCHASE=PURCHASE)
        tree = ast.parse((ROOT/'discord_bot/notification_worker.py').read_text(encoding='utf-8'))
        nodes = [n for n in tree.body if isinstance(n,ast.FunctionDef) or (isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('ACTIVE_POLL_SECONDS','MAX_IDLE_POLL_SECONDS') for t in n.targets))]
        exec(compile(ast.Module(body=nodes,type_ignores=[]),'worker','exec'),self.ns)
        self.ns['attach_notification_worker'](self.bot)
    def tearDown(self): self.engine.dispose()
    def poll(self): asyncio.run(self.loop.function())
    def add(self, kind='slot_request', status='pending', attempts=0, due=None, guild='101'):
        with self.Session() as db:
            cfg = DiscordNotification(streamer_id=1,event_type=kind,guild_id='101',channel_id='201',enabled=True,message_template=DEFAULTS.get(kind,'slot'))
            db.add(cfg);db.flush()
            row=NotificationDelivery(streamer_id=1,notification_id=cfg.id,event_type=kind,idempotency_key=str(cfg.id),destination_guild_id=guild,destination_channel_id='201',message_content='fictional',status=status,attempts=attempts,max_attempts=3,next_retry_at=due)
            db.add(row);db.flush();rid=row.id;db.commit();return rid
    def state(self,rid):
        with self.Session() as db:
            r=db.get(NotificationDelivery,rid)
            return r.status,r.attempts,r.discord_message_id
    def test_idle_backoff_and_bound(self):
        observed=[]
        for _ in range(6): self.poll();observed.append(self.loop.seconds)
        self.assertEqual(observed,[2,4,5,5,5,5])
        self.channel.send.assert_not_awaited()
    def test_work_restores_throughput(self):
        for _ in range(3): self.poll()
        rid=self.add();self.poll()
        self.assertEqual(self.loop.seconds,1)
        self.assertEqual(self.state(rid),('sent',1,'999'))
        self.poll();self.channel.send.assert_awaited_once()
    def test_legacy_retry_preserved(self):
        rid=self.add();self.channel.send.side_effect=RuntimeError('fictional transport failure');self.poll()
        self.assertEqual(self.state(rid)[:2],('pending',1));self.poll()
        self.channel.send.assert_awaited_once()
    def test_legacy_final_failure_preserved(self):
        rid=self.add(attempts=2);self.channel.send.side_effect=RuntimeError('fictional failure');self.poll()
        self.assertEqual(self.state(rid)[:2],('failed',3))
    def test_economy_uncertain_not_replayed(self):
        rid=self.add(POINTS);self.channel.send.side_effect=RuntimeError('fictional uncertainty');self.poll();self.poll()
        self.assertEqual(self.state(rid)[:2],('uncertain',1));self.channel.send.assert_awaited_once()
    def test_interrupted_economy_recovered_without_resend(self):
        rid=self.add(PURCHASE,'sending',1,datetime.now(timezone.utc)-timedelta(seconds=1));self.poll()
        self.assertEqual(self.state(rid)[:2],('uncertain',1));self.assertEqual(self.loop.seconds,1);self.channel.send.assert_not_awaited()
    def test_guild_mismatch_not_sent(self):
        rid=self.add(guild='wrong');self.poll()
        self.assertEqual(self.state(rid)[:2],('failed',0));self.channel.send.assert_not_awaited()
    def test_idle_poll_count_model(self):
        # Simulate one hour of empty queue, not a measured database benchmark.
        interval=1; elapsed=0; count=0
        while elapsed<3600:
            count+=1;interval=self.ns['next_poll_interval'](interval,False);elapsed+=interval
        print(f'Idle poll model: {count}/3600 checks per hour')
        self.assertLessEqual(count,725)
if __name__=='__main__': unittest.main(verbosity=2)
