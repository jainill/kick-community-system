import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from backend.app.database.base import Base
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.shop_item import ShopItem
from backend.app.models.shop_purchase import ShopPurchase
from backend.app.models.slot_queue import StreamerChatSettings, SlotRequest, SlotCooldown
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.system_setting import SystemSetting
from backend.app.models.chat_command import ChatCommand
from backend.app.models.webhook_event import WebhookEvent
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.models.community_registration import CommunityRegistrationEvent, CommunityRegistrationSession
from backend.app.models.owner_alert_dispatch import OwnerAlertDispatch
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.audit_log import AuditLog
from backend.app.services.slot_queue_service import submit_slot_request, get_slot_settings, duplicate_pending_slot
from backend.app.services.shop_notifications import (POINTS,PURCHASE,STAGE,DEFAULTS,stage_reward_notice,batch_due_rewards,
    reward_messages,validate_template,current_destination,queue_purchase_notice)
from backend.app.services.community_shop_service import purchase_shop_item
from backend.app.services.public_shop import catalog, public_shop_url
from backend.app.services.webhook_delivery_guard import claim_chat_event
from backend.app.services.live_feature_policy import disabled_live_features, KEY
from backend.app.services.platform_operations import CATEGORY,write_setting
from backend.app.services.service_policy import dashboard_policy
from backend.app.services.owner_security_digest import dispatch_security_digest
from backend.app.services.economy_rewards import award_chat,EconomyRules

G1='123456789012345678';G2='123456789012345679';C1='223456789012345678';C2='223456789012345679'
T=datetime(2026,12,5,12,0,1,tzinfo=timezone.utc)

class FinalFunctionalityTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        for m in (Streamer,User,PointsAccount,PointsTransaction,ShopItem,ShopPurchase,StreamerChatSettings,SlotRequest,SlotCooldown,
                  DiscordNotification,NotificationDelivery,SystemSetting,ChatCommand,WebhookEvent,OwnerSecurityEvent,CommunityRegistrationEvent,
                  CommunityRegistrationSession,OwnerAlertDispatch,PlatformAccount,AuditLog):
            m.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.db.add_all([Streamer(id=1,name='Alpha',slug='alpha',discord_guild_id=G1,is_active=True),Streamer(id=2,name='Beta',slug='beta',discord_guild_id=G2,is_active=True),Streamer(id=3,name='Suspended',slug='suspended',is_active=False)])
        self.db.add_all([User(id=1,streamer_id=1,kick_username='alpha',kick_user_id='101',discord_id='1',status='approved'),User(id=2,streamer_id=1,kick_username='beta',kick_user_id='102',discord_id='2',status='approved'),User(id=3,streamer_id=2,kick_username='alpha',discord_id='1',status='approved')])
        self.db.add(PointsAccount(streamer_id=1,user_id=1,balance=100,lifetime_earned=100,lifetime_spent=0))
        self.db.commit()
    def tearDown(self):self.db.close();self.engine.dispose()
    def config(self,kind=POINTS,tenant=1,channel=C1):
        cfg=DiscordNotification(streamer_id=tenant,event_type=kind,guild_id=G1 if tenant==1 else G2,channel_id=channel,enabled=True,message_template=DEFAULTS.get(kind,'Slot {slot_name}'))
        self.db.add(cfg);self.db.commit();return cfg
    def slot_settings(self,tenant,enabled):
        row=get_slot_settings(self.db,tenant);row.cooldown_minutes=0;row.prevent_duplicate_slots=enabled;self.db.commit();return row
    def test_duplicate_slot_toggle_and_isolation(self):
        self.slot_settings(1,True);self.slot_settings(2,True);self.config('slot_request')
        self.assertIn('added',submit_slot_request(self.db,1,'alpha','Gates of Olympus','one'))
        self.assertIn('already in',submit_slot_request(self.db,1,'beta',' gates  OF olympus ','two'))
        self.assertEqual(self.db.query(NotificationDelivery).count(),1)
        self.assertIn('added',submit_slot_request(self.db,2,'alpha','Gates of Olympus','three'))
        self.assertIn('added',submit_slot_request(self.db,1,'beta','Sweet Bonanza','four'))
        self.assertTrue(duplicate_pending_slot(self.db,1,'Gates OF Olympus'))
    def test_slot_off_completed_and_replay(self):
        row=self.slot_settings(1,False)
        self.assertIn('added',submit_slot_request(self.db,1,'alpha','Same','1'))
        self.assertIn('added',submit_slot_request(self.db,1,'beta','same','2'))
        self.assertIn('already received',submit_slot_request(self.db,1,'alpha','Same','1'))
        row.prevent_duplicate_slots=True;self.db.commit()
        self.assertIn('already in',submit_slot_request(self.db,1,'alpha','same','3'))
        self.db.query(SlotRequest).update({'status':'completed'});self.db.commit()
        self.assertIn('added',submit_slot_request(self.db,1,'alpha','same','3'))
    def test_rewards_batch_interval_restart_and_replay(self):
        self.config();self.config(POINTS,2,C2)
        stage_reward_notice(self.db,1,'alpha','a',{'chat':10,'daily':50},15,T);self.db.commit()
        stage_reward_notice(self.db,1,'beta','b',{'chat':10},15,T+timedelta(seconds=3));self.db.commit()
        stage_reward_notice(self.db,1,'alpha','a',{'chat':10},15,T);self.db.commit()
        stage_reward_notice(self.db,2,'alpha','a',{'chat':7},15,T);self.db.commit()
        self.db.close();self.db=Session(self.engine,autoflush=False)
        self.assertEqual(batch_due_rewards(self.db,T+timedelta(seconds=10)),0)
        self.assertEqual(batch_due_rewards(self.db,T+timedelta(seconds=15)),2);self.db.commit()
        notice=self.db.query(NotificationDelivery).filter_by(streamer_id=1,event_type=POINTS).one()
        self.assertIn('10 points received by: alpha, beta',notice.message_content)
        self.assertIn('Daily bonus: 50 points received by: alpha',notice.message_content)
        self.assertEqual(notice.destination_channel_id,C1)
        self.assertEqual(batch_due_rewards(self.db,T+timedelta(seconds=15)),1);self.db.commit()
        self.assertEqual(batch_due_rewards(self.db,T+timedelta(seconds=20)),0)
        self.assertEqual(self.db.query(NotificationDelivery).filter_by(event_type=POINTS).count(),2)
        self.assertEqual(self.db.query(NotificationDelivery).filter_by(event_type=STAGE,status='batched').count(),3)
    def test_message_chunking_and_template(self):
        records=[SimpleNamespace(payload={'username':f'viewer{i:04d}'+('x'*90),'awards':{'chat':10}}) for i in range(200)]
        records += [SimpleNamespace(payload={'username':'VIEWER0000'+('x'*90),'awards':{'chat':10}})]
        messages=reward_messages(records,'Rewards: {rewards}')
        self.assertGreater(len(messages),1);self.assertTrue(all(len(x)<=1800 for x in messages))
        self.assertIn('20 points received by:', '\n'.join(messages))
        for i in range(200):self.assertEqual('\n'.join(messages).count(f'viewer{i:04d}'+'x'*90),1)
        with self.assertRaises(ValueError):validate_template(POINTS,'No rewards')
    def test_destination_change_and_disabled(self):
        stage_reward_notice(self.db,1,'alpha','none',{'chat':10},15,T);self.db.commit();self.assertEqual(self.db.query(NotificationDelivery).count(),0)
        cfg=self.config();stage_reward_notice(self.db,1,'alpha','a',{'chat':10},15,T);self.db.commit()
        cfg.channel_id=C2;self.db.commit();batch_due_rewards(self.db,T+timedelta(seconds=15));self.db.commit()
        self.assertEqual(self.db.query(NotificationDelivery).filter_by(status='cancelled').count(),1)
        self.assertEqual(self.db.query(NotificationDelivery).filter_by(event_type=POINTS).count(),0)
    def test_actual_reward_ledger_unchanged(self):
        self.config();rules=EconomyRules(chat_enabled=True,chat_points=10,chat_interval_seconds=15,daily_enabled=True,daily_points=50)
        sender={'username':'alpha','user_id':101}
        awards=award_chat(self.db,1,sender,'hello','ev',T,rules);stage_reward_notice(self.db,1,'alpha','ev',awards,15,T);self.db.commit()
        self.assertEqual(awards,{'daily':50,'chat':10});self.assertEqual(self.db.query(PointsAccount).filter_by(user_id=1).one().balance,160)
        self.assertEqual(award_chat(self.db,1,sender,'hello','ev',T+timedelta(seconds=60),rules),{});self.db.rollback()
        self.assertEqual(self.db.query(PointsTransaction).count(),2)
    def test_purchase_success_only_and_webhook_replay(self):
        self.config(PURCHASE,1,C2)
        self.db.add(ShopItem(streamer_id=1,name='Reward',price=25,inventory=1,enabled=True));self.db.commit()
        self.assertTrue(claim_chat_event(self.db,1,'event'))
        self.assertIn('successful',purchase_shop_item(self.db,1,'alpha','Reward',notify=True,kick_message_id='event'))
        self.assertIn('already received',purchase_shop_item(self.db,1,'alpha','Reward',notify=True,kick_message_id='event'))
        self.assertFalse(claim_chat_event(self.db,1,'event'))
        self.assertIn('out of stock',purchase_shop_item(self.db,1,'alpha','Reward',notify=True));self.db.rollback()
        self.assertEqual(self.db.query(ShopPurchase).count(),1);self.assertEqual(self.db.query(PointsAccount).one().balance,75)
        notice=self.db.query(NotificationDelivery).filter_by(event_type=PURCHASE).one()
        self.assertIn('alpha bought Reward for 25 points',notice.message_content);self.assertEqual(notice.destination_channel_id,C2)
        self.assertTrue(current_destination(self.db,notice));self.db.query(DiscordNotification).filter_by(event_type=PURCHASE).one().enabled=False;self.db.flush()
        self.assertFalse(current_destination(self.db,notice))
    def test_notification_queue_failure_nonfatal(self):
        self.db.add(ShopItem(streamer_id=1,name='Reward',price=25,inventory=1,enabled=True));self.db.commit()
        with patch('backend.app.services.shop_notifications.queue_purchase_notice',side_effect=RuntimeError('fake queue failure')):
            self.assertIn('successful',purchase_shop_item(self.db,1,'alpha','Reward',notify=True))
        self.assertEqual(self.db.query(PointsAccount).one().balance,75);self.assertEqual(self.db.query(ShopPurchase).count(),1)
    def test_public_catalog_and_safe_commands(self):
        from backend.app.api.public_shop import shop_page,public_shop
        self.db.add_all([ShopItem(streamer_id=1,name='Reward <script>',description='<img onerror=alert(1)>',price=25,inventory=2,enabled=True),ShopItem(streamer_id=1,name='Hidden',price=1,enabled=False),ShopItem(streamer_id=1,name='Custom',price=2,purchase_command='!custom',inventory=0,enabled=True),ShopItem(streamer_id=2,name='Other tenant',price=1,enabled=True)]);self.db.commit()
        rows=catalog(self.db,self.db.get(Streamer,1));self.assertEqual(len(rows),2)
        item=next(x for x in rows if x['name'].startswith('Reward'));self.assertEqual(item['command'],'!buy Reward <script>');self.assertTrue(item['available']);self.assertFalse(next(x for x in rows if x['name']=='Custom')['available'])
        body=shop_page('Alpha',rows).body.decode();self.assertIn('&lt;script&gt;',body);self.assertNotIn('<img onerror=',body);self.assertNotIn('Other tenant',body);self.assertNotIn('Hidden',body)
        self.assertEqual(public_shop('suspended',self.db).status_code,404)
        self.assertEqual(public_shop_url(SimpleNamespace(COMMUNITY_REGISTRATION_ORIGIN='https://shop.example.test'),'alpha'),'https://shop.example.test/shop/alpha')
        self.assertIsNone(public_shop_url(SimpleNamespace(COMMUNITY_REGISTRATION_ORIGIN='http://localhost:8000'),'alpha'))
    def test_live_policy_independence(self):
        from backend.app.api.public_shop import public_shop
        self.assertEqual(disabled_live_features(self.db,1),frozenset())
        write_setting(self.db,1,'dashboard_policy',{'disabled_sections':['points-shop'],'maintenance':True});self.db.commit()
        self.assertEqual(public_shop('alpha',self.db).status_code,200)
        write_setting(self.db,1,KEY,['points-shop','commands']);self.db.commit()
        self.assertEqual(public_shop('alpha',self.db).status_code,404);self.assertEqual(public_shop('beta',self.db).status_code,200)
        self.assertTrue(dashboard_policy(self.db,1).maintenance);self.assertFalse(disabled_live_features(self.db,2))
    def test_settings_api_roles_and_tenant_scope(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from backend.app.api.economy_notifications import router
        from backend.app.api.auth_dependencies import get_current_dashboard_user
        from backend.app.database.dependencies import get_db
        app=FastAPI();app.include_router(router)
        def dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=dep
        with TestClient(app) as client:
            self.assertEqual(client.get('/points-shop/notifications').status_code,401)
            app.dependency_overrides[get_current_dashboard_user]=lambda:SimpleNamespace(streamer_id=1,role='moderator')
            self.assertEqual(client.get('/points-shop/notifications').status_code,403)
            app.dependency_overrides[get_current_dashboard_user]=lambda:SimpleNamespace(streamer_id=1,role='owner')
            self.assertEqual(client.put('/points-shop/notifications/points_rewards',json={'enabled':True,'channel_id':C1,'message_template':'{rewards}'}).status_code,200)
            self.assertEqual(client.put('/points-shop/notifications/shop_purchase',json={'enabled':True,'channel_id':C2,'message_template':DEFAULTS[PURCHASE]}).status_code,200)
            data=client.get('/points-shop/notifications').json()['settings'];self.assertEqual(data[POINTS]['channel_id'],C1);self.assertEqual(data[PURCHASE]['channel_id'],C2)
            app.dependency_overrides[get_current_dashboard_user]=lambda:SimpleNamespace(streamer_id=2,role='owner')
            self.assertFalse(client.get('/points-shop/notifications').json()['settings'][POINTS]['enabled'])
    def test_owner_live_policy_auth(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from backend.app.api.owner_control import router
        from backend.app.api.platform_auth_dependencies import get_current_platform_account
        from backend.app.database.dependencies import get_db
        from backend.app.services.password_service import hash_password
        app=FastAPI();app.include_router(router)
        def dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=dep
        self.db.add(PlatformAccount(id=1,username='owner',password_hash=hash_password('testpassword123'),is_active=True));self.db.commit()
        with TestClient(app) as client:
            path='/platform/control/streamers/1/live-features'
            self.assertEqual(client.get(path).status_code,401)
            owner=self.db.get(PlatformAccount,1);app.dependency_overrides[get_current_platform_account]=lambda:owner
            self.assertEqual(client.post(path,json={'password':'bad','disabled_sections':['points-shop']}).status_code,403)
            self.assertEqual(client.post(path,json={'password':'testpassword123','disabled_sections':['points-shop']}).status_code,200)
            self.assertEqual(client.get(path).json()['disabled_sections'],['points-shop'])
            self.assertEqual(client.get('/platform/control/streamers/2/live-features').json()['disabled_sections'],[])
    def test_vpn_clear_event_without_identity_link(self):
        from backend.app.services.community_registration import finish,now
        row=CommunityRegistrationSession(streamer_id=1,guild_id=G1,discord_id='100000000000000099',token_hash='test',stage='checking',created_at=now(),expires_at=now()+timedelta(minutes=1))
        self.db.add(row);self.db.commit()
        settings=SimpleNamespace(COMMUNITY_REGISTRATION_IP_ENABLED=False,COMMUNITY_REGISTRATION_IP_KEY=None)
        self.assertEqual(finish(self.db,row,'newkick','newrain',SimpleNamespace(client=None),settings,network_result='clear'),'approved')
        event=self.db.query(CommunityRegistrationEvent).filter_by(event_type='vpn_check_clear').one();self.assertIsNone(event.user_id);self.assertIsNone(event.encrypted_ip)
    def test_security_digest_opt_in_threshold_and_replay(self):
        self.db.add_all([OwnerSecurityEvent(scope='platform',successful=False,created_at=T,encrypted_ip='SECRET_ENCRYPTED_VALUE') for _ in range(5)]);self.db.commit()
        sent=[];send=lambda *args:sent.append(args)
        self.assertFalse(dispatch_security_digest(self.db,SimpleNamespace(OWNER_EMAIL_SECURITY_ALERTS=False),T,send))
        settings=SimpleNamespace(OWNER_EMAIL_SECURITY_ALERTS=True)
        self.assertTrue(dispatch_security_digest(self.db,settings,T,send));self.assertFalse(dispatch_security_digest(self.db,settings,T,send))
        self.assertEqual(len(sent),1);self.assertNotIn('SECRET_ENCRYPTED_VALUE',sent[0][2]);self.assertIn('5 failed owner sign-ins',sent[0][2])
    def test_additive_migration(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        m=import_module('backend.alembic.versions.c37d01f2b396_duplicate_slots');e=create_engine('sqlite://')
        with e.begin() as c:
            c.execute(text('CREATE TABLE streamer_chat_settings (id INTEGER PRIMARY KEY)'));c.execute(text('INSERT INTO streamer_chat_settings (id) VALUES (1)'))
            with Operations.context(MigrationContext.configure(c)):
                m.upgrade();self.assertEqual(c.execute(text('SELECT prevent_duplicate_slots FROM streamer_chat_settings')).scalar(),0)
                self.assertIn('owner_alert_dispatches',inspect(c).get_table_names());m.downgrade();self.assertEqual(c.execute(text('SELECT id FROM streamer_chat_settings')).scalar(),1)
        e.dispose()
