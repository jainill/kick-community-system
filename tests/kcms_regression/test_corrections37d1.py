import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.shop_item import ShopItem
from backend.app.models.shop_purchase import ShopPurchase
from backend.app.models.slot_queue import StreamerChatSettings
from backend.app.models.system_setting import SystemSetting
from backend.app.models.chat_command import ChatCommand
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.community_registration import CommunityRegistrationSession, CommunityRegistrationEvent
from backend.app.services.registration_vpn import classify
from backend.app.services.shop_chat_reply import compose_shop_reply, delivery_ack, send_shop_reply, FALLBACK, fits
from backend.app.services.economy_rewards import EconomyRules, award_chat
from backend.app.services.shop_notifications import stage_reward_notice, batch_due_rewards, POINTS, STAGE, DEFAULTS
from backend.app.services.community_registration import finish, now

ADDR='2001:4860:4860::8888'
ORIGIN='https://public.example.test'
GUILD='123456789012345678'
CHANNEL='223456789012345678'
T=datetime(2026,12,5,12,0,1,tzinfo=timezone.utc)

class ShopReplyTests(unittest.TestCase):
    def setUp(self):
        self.streamer=SimpleNamespace(id=1,slug='development')
        self.settings=SimpleNamespace(COMMUNITY_REGISTRATION_ORIGIN=ORIGIN)
    def test_default_shop_does_not_need_inventory(self):
        with patch('backend.app.services.shop_chat_reply.get_shop_items',side_effect=AssertionError('unnecessary query')):
            text, link=compose_shop_reply(None,self.streamer,self.settings,{'response':''},'viewer','')
        self.assertEqual(link,ORIGIN+'/shop/development'); self.assertIn(link,text)
    def test_custom_template_and_fallback_listing(self):
        cfg={'name':'!shop','response':'Rewards: {items}'}
        with patch('backend.app.services.shop_chat_reply.get_shop_items',return_value=[SimpleNamespace(name='Reward',price=25)]):
            text,link=compose_shop_reply(None,self.streamer,self.settings,cfg,'viewer','')
            self.assertIn('Rewards: Reward: 25 points',text);self.assertIn(link,text)
            text,link=compose_shop_reply(None,self.streamer,SimpleNamespace(COMMUNITY_REGISTRATION_ORIGIN=None),cfg,'viewer','')
            self.assertEqual(text,'Rewards: Reward: 25 points');self.assertIsNone(link)
    def test_oversized_custom_response_keeps_valid_link(self):
        cfg={'name':'!shop','response':'{response} '+('x'*460)}
        with patch('backend.app.services.shop_chat_reply.get_shop_items',return_value=[SimpleNamespace(name='Reward',price=25)]):
            text,link=compose_shop_reply(None,self.streamer,self.settings,cfg,'viewer','')
        self.assertTrue(fits(text));self.assertIn(link,text)
    def test_ack_requires_actual_boolean(self):
        self.assertTrue(delivery_ack({'data':{'is_sent':True}}));self.assertFalse(delivery_ack({'data':{'is_sent':False}}))
        for data in ({},{'data':{}},{'data':{'is_sent':'false'}},None):self.assertIsNone(delivery_ack(data))

class ShopDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_rejection_one_plain_text_fallback(self):
        sender=AsyncMock(side_effect=[{'data':{'is_sent':False}},{'data':{'is_sent':True}}])
        link=ORIGIN+'/shop/development'
        await send_shop_reply(sender,None,1,100,'Shop: '+link,link)
        self.assertEqual(sender.await_count,2);self.assertEqual(sender.await_args.kwargs['message'],FALLBACK);self.assertNotIn('https',FALLBACK)
    async def test_success_and_uncertainty_no_retries(self):
        for response in ({'data':{'is_sent':True}},{}):
            sender=AsyncMock(return_value=response);await send_shop_reply(sender,None,1,100,ORIGIN,ORIGIN);self.assertEqual(sender.await_count,1)
        sender=AsyncMock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):await send_shop_reply(sender,None,1,100,ORIGIN,ORIGIN)
        self.assertEqual(sender.await_count,1)

class NetworkClassificationTests(unittest.TestCase):
    def test_hosting_not_confirmed_vpn(self):
        row={'detections':{'vpn':False,'proxy':False,'tor':False,'hosting':True,'confidence':100}}
        data={'status':'ok',ADDR:row}
        self.assertEqual(classify(data,ADDR),'hosting')
        row['detections']['vpn']=True;self.assertEqual(classify(data,ADDR),'detected')
        row['detections']['confidence']=40;self.assertEqual(classify(data,ADDR),'uncertain')
    def test_network_type_fallback_and_clear(self):
        row={'detections':{'vpn':False,'proxy':False,'tor':False,'hosting':False},'network':{'type':'Hosting'}}
        data={'status':'ok',ADDR:row};self.assertEqual(classify(data,ADDR),'hosting')
        row['network']['type']='Residential';self.assertEqual(classify(data,ADDR),'clear')
        row['detections']['hosting']='true';self.assertEqual(classify(data,ADDR),'unavailable')
        self.assertEqual(classify(data,'8.8.8.8'),'unavailable')

class LiveDataPathTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://')
        for model in (Streamer,User,PointsAccount,PointsTransaction,ShopItem,ShopPurchase,StreamerChatSettings,SystemSetting,ChatCommand,DiscordNotification,NotificationDelivery,CommunityRegistrationSession,CommunityRegistrationEvent):
            model.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.db.add(Streamer(id=1,name='Development',slug='development',discord_guild_id=GUILD,is_active=True))
        self.db.add(User(id=1,streamer_id=1,discord_id='101',kick_username='viewer',kick_user_id='101',status='approved'))
        self.db.add(DiscordNotification(streamer_id=1,event_type=POINTS,guild_id=GUILD,channel_id=CHANNEL,enabled=True,message_template=DEFAULTS[POINTS]))
        self.db.commit()
    def tearDown(self): self.db.close();self.engine.dispose()
    def test_daily_only_actual_award_through_batch(self):
        rules=EconomyRules(chat_enabled=False,chat_interval_seconds=15,daily_enabled=True,daily_points=50)
        sender={'username':'viewer','user_id':101}
        awards=award_chat(self.db,1,sender,'hello','evt',T,rules)
        self.assertEqual(awards,{'daily':50});self.assertEqual(stage_reward_notice(self.db,1,'viewer','evt',awards,15,T),'staged');self.db.commit()
        self.assertEqual(stage_reward_notice(self.db,1,'viewer','evt',awards,15,T),'already_staged');self.db.rollback()
        self.assertEqual(batch_due_rewards(self.db,T+timedelta(seconds=15)),1);self.db.commit()
        notice=self.db.query(NotificationDelivery).filter_by(event_type=POINTS).one()
        self.assertIn('Daily bonus: 50 points received by: viewer',notice.message_content)
        self.assertEqual(notice.destination_channel_id,CHANNEL)
        self.assertEqual(self.db.query(PointsAccount).one().balance,50)
        self.assertEqual(award_chat(self.db,1,sender,'again','evt2',T+timedelta(seconds=60),rules),{})
        self.db.rollback();self.assertEqual(self.db.query(PointsTransaction).count(),1)
    def test_hosting_registration_stays_approved_and_anonymous_event(self):
        row=CommunityRegistrationSession(streamer_id=1,guild_id=GUILD,discord_id='100000000000000102',token_hash='x'*64,stage='verified',created_at=now(),expires_at=now()+timedelta(minutes=1))
        self.db.add(row);self.db.commit()
        settings=SimpleNamespace(COMMUNITY_REGISTRATION_IP_ENABLED=False,COMMUNITY_REGISTRATION_IP_KEY=None)
        self.assertEqual(finish(self.db,row,'newviewer','newrain',SimpleNamespace(client=None),settings,network_result='hosting'),'approved')
        event=self.db.query(CommunityRegistrationEvent).filter_by(event_type='vpn_check_hosting').one()
        reg=self.db.query(CommunityRegistrationEvent).filter_by(event_type='registration_completed').one()
        self.assertIsNone(event.user_id);self.assertIsNone(event.encrypted_ip);self.assertEqual(event.created_at,reg.created_at)
