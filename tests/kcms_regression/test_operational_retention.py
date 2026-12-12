"""Retention tests use only disposable in-memory SQLite; no configured DB."""
import sys, unittest
from pathlib import Path
from datetime import datetime, timedelta, timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.slot_queue import SlotRequest, SlotCooldown
from backend.app.models.giveaway import Giveaway
from backend.app.models.giveaway_entry import GiveawayEntry
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.system_setting import SystemSetting
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.audit_log import AuditLog
from backend.app.services.operational_retention import cleanup_operational

class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://')
        @event.listens_for(self.engine,'connect')
        def fk(conn, rec): conn.execute('PRAGMA foreign_keys=ON')
        for model in (Streamer,User,PlatformAccount,DiscordNotification,SlotRequest,SlotCooldown,Giveaway,GiveawayEntry,GiveawayDraw,SystemSetting,NotificationDelivery,AuditLog):
            model.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.now=datetime(2026,12,9,tzinfo=timezone.utc)
        self.old=self.now-timedelta(days=31)
        self.new=self.now-timedelta(days=29)
        for i in (1,2): self.db.add(Streamer(id=i,name=f'Tenant {i}',slug=f'tenant{i}'))
        self.db.flush()
        for i in range(1,5): self.db.add(User(id=i,streamer_id=1 if i<4 else 2,discord_id=str(i)))
        self.db.commit()
    def tearDown(self): self.db.close();self.engine.dispose()
    def slot(self,i,status='completed',when=None,user=1,tenant=1):
        self.db.add(SlotRequest(id=i,streamer_id=tenant,user_id=user,kick_username='fictional',slot_name='slot',status=status,created_at=self.old,completed_at=None if status=='pending' else (when or self.old)))
    def gw(self,i,active=False,when=None,tenant=1):
        self.db.add(Giveaway(id=i,streamer_id=tenant,keyword='fictional',is_active=active,created_at=self.old,ended_at=None if active else (when or self.old)))
        self.db.flush()
    def delivery(self,key,event_type='slot_request',status='sent',tenant=1,when=None):
        self.db.add(NotificationDelivery(streamer_id=tenant,event_type=event_type,idempotency_key=key,destination_guild_id='1',destination_channel_id='2',message_content='test',status=status,delivered_at=(when or self.old) if status=='sent' else None))
    def draw(self,gid,status='paid_recorded',delivery='sent'):
        self.db.add(GiveawayDraw(id=gid,streamer_id=1,giveaway_id=gid,winners=[{'user_id':1}],entry_count=1,entry_snapshot=[],snapshot_hash='test',drawn_at=self.old))
        self.db.add(SystemSetting(streamer_id=1,category='giveaway_claim',key=f'{gid}:1',value={'giveaway_id':gid,'status':status}))
        if delivery:self.delivery(f'giveaway-payout:{gid}:1','giveaway_payout',delivery)
    def run_cleanup(self):
        self.db.commit(); return cleanup_operational(self.db,self.now)
    def test_slot_cutoff_pending_and_tenant(self):
        self.slot(1);self.slot(2,when=self.new);self.slot(3,'pending',user=2);self.slot(4,user=2);self.slot(5,user=4,tenant=2)
        self.slot(6,when=self.now-timedelta(days=30));self.slot(7,'removed',user=3)
        self.assertEqual(self.run_cleanup()['slots'],3)
        self.assertEqual({r.id for r in self.db.query(SlotRequest)}, {2,3,4,6})
    def test_delivery_protection(self):
        for i,status in enumerate(('sent','failed','pending','sending','uncertain'),1): self.slot(i);self.delivery(f'slot_request:{i}',status=status)
        self.slot(6);self.delivery('slot_request:6',when=self.new)
        self.delivery('economy','points_award')
        counts=self.run_cleanup();self.assertEqual((counts['slots'],counts['deliveries']),(1,1));self.assertEqual(self.db.query(NotificationDelivery).count(),6)
    def test_giveaway_empty_undrawn_and_active(self):
        self.gw(1);self.gw(2,True);self.gw(3,when=self.new);self.gw(4,tenant=2)
        self.db.add(GiveawayEntry(streamer_id=1,giveaway_id=1,user_id=1,kick_username='fictional'))
        self.db.add(SystemSetting(streamer_id=1,category='giveaway_engine',key='draw:1',value='secure_sample_v1'))
        self.db.add(SystemSetting(streamer_id=1,category='giveaway_engine',key='mode',value='rotation_v1'))
        counts=self.run_cleanup();self.assertEqual((counts['giveaways'],counts['entries']),(2,1));self.assertEqual({g.id for g in self.db.query(Giveaway)}, {2,3});self.assertEqual(self.db.query(SystemSetting).one().key,'mode')
    def test_draw_evidence_and_unresolved_claims(self):
        for i in range(1,5):self.gw(i)
        self.draw(1);self.draw(2,'awaiting',None);self.draw(3,'paid_recorded','failed');self.draw(4,'dismissed',None)
        self.assertEqual(self.run_cleanup()['archived_drawn'],2)
        self.assertEqual({s.key for s in self.db.query(SystemSetting).filter_by(category='giveaway_history_hidden')},{'1','4'})
        self.assertEqual(self.db.query(GiveawayDraw).count(),4);self.assertEqual(self.db.query(Giveaway).count(),4)
        self.assertEqual(self.db.query(NotificationDelivery).count(),2)
        self.assertFalse(any(self.run_cleanup().values()))
    def test_audit_allowlist(self):
        for action,stamp in [('slot_request_completed',self.old),('slot_request_removed',self.new),('platform_giveaway_default_changed',self.old),('slot_request_randomly_selected',self.old),('giveaway_payout_confirmed',self.old)]:
            self.db.add(AuditLog(streamer_id=1,action=action,created_at=stamp))
        self.assertEqual(self.run_cleanup()['logs'],1);self.assertEqual(self.db.query(AuditLog).count(),4)
    def test_owner_routine_logs_expire_but_security_and_administration_do_not(self):
        for action,stamp in [('platform_community_intelligence_viewed',self.old),('platform_database_records_viewed',self.new),('platform_community_intelligence_ip_revealed',self.old),('platform_community_intelligence_note_added',self.old),('platform_database_backup_created',self.old)]:
            self.db.add(AuditLog(action=action,created_at=stamp))
        self.assertEqual(self.run_cleanup()['logs'],1)
        self.assertEqual(self.db.query(AuditLog).count(),4)
    def test_cross_tenant_reference_retained(self):
        self.gw(1);self.db.add(GiveawayEntry(streamer_id=2,giveaway_id=1,user_id=4,kick_username='fictional'))
        self.assertEqual(self.run_cleanup()['giveaways'],0);self.assertEqual(self.db.query(GiveawayEntry).count(),1)
if __name__=='__main__':unittest.main(verbosity=2)
