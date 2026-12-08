import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.shop_item import ShopItem
from backend.app.models.shop_purchase import ShopPurchase
from backend.app.models.system_setting import SystemSetting
from backend.app.models.chat_command import ChatCommand
from backend.app.models.slot_queue import StreamerChatSettings
from backend.app.models.discord_notification import DiscordNotification
from backend.app.services.community_shop_service import purchase_shop_item
from backend.app.services.shop_limit_period import period_start, period_label
from backend.app.services.config_transfer_extended import extended_snapshot, extended_merge, ExtendedTransfer
from backend.app.services.public_shop import catalog
from pydantic import ValidationError

T = datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc)

class LimitTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        for m in (Streamer, User, PointsAccount, PointsTransaction, ShopItem, ShopPurchase, SystemSetting, ChatCommand, StreamerChatSettings, DiscordNotification):
            m.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.db.add_all([Streamer(id=1,name='A',slug='a',is_active=True),Streamer(id=2,name='B',slug='b',is_active=True),User(id=1,streamer_id=1,kick_username='viewer',discord_id='1',status='approved'),User(id=2,streamer_id=1,kick_username='other',discord_id='2',status='approved'),User(id=3,streamer_id=2,kick_username='viewer',discord_id='1',status='approved')])
        for uid,tenant in [(1,1),(2,1),(3,2)]: self.db.add(PointsAccount(streamer_id=tenant,user_id=uid,balance=100,lifetime_earned=100,lifetime_spent=0))
        self.item=ShopItem(id=1,streamer_id=1,name='Reward',price=10,inventory=20,per_user_limit=1,enabled=True)
        self.db.add_all([self.item,ShopItem(id=2,streamer_id=2,name='Reward',price=10,inventory=20,per_user_limit=1,enabled=True)])
        self.db.commit()
    def tearDown(self): self.db.close();self.engine.dispose()
    def buy(self,at=T,tenant=1,user='viewer'):
        with patch('backend.app.services.community_shop_service.datetime') as clock:
            clock.now.return_value=at
            result=purchase_shop_item(self.db,tenant,user,'Reward')
        self.db.rollback()
        return result
    def period(self,value):
        self.item.per_user_limit_period=value;self.db.commit()
    def test_lifetime_default_and_restock(self):
        self.assertEqual(self.item.per_user_limit_period,'lifetime');self.assertIn('successful',self.buy());self.item.inventory=50;self.db.commit();self.assertIn('purchase limit',self.buy(T+timedelta(days=400)))
        self.assertEqual(self.db.query(PointsAccount).filter_by(user_id=1).one().balance,90)
    def test_daily_utc_boundary(self):
        self.period('daily');self.assertIn('successful',self.buy(T-timedelta(seconds=1)));self.assertIn('successful',self.buy(T));self.assertIn('purchase limit',self.buy(T+timedelta(hours=23)))
    def test_weekly_monday_boundary(self):
        self.period('weekly');self.assertIn('successful',self.buy(T-timedelta(seconds=1)));self.assertIn('successful',self.buy(T));self.assertIn('purchase limit',self.buy(T+timedelta(days=6)))
    def test_month_boundary(self):
        self.period('monthly');start=T.replace(day=1);self.assertIn('successful',self.buy(start-timedelta(seconds=1)));self.assertIn('successful',self.buy(start));self.assertIn('purchase limit',self.buy(T))
    def test_refunds_excluded_and_other_users_isolated(self):
        self.period('daily');self.assertIn('successful',self.buy());self.assertIn('purchase limit',self.buy());self.db.query(ShopPurchase).filter_by(user_id=1).one().status='refunded';self.db.commit();self.assertIn('successful',self.buy());self.assertIn('successful',self.buy(user='other'));self.assertIn('successful',self.buy(tenant=2))
    def test_global_limit_not_reset(self):
        self.period('daily');self.item.global_purchase_limit=1;self.db.commit();self.assertIn('successful',self.buy());self.assertIn('purchase limit',self.buy(T+timedelta(days=1)))
    def test_unlimited_user_limit(self):
        self.period('daily');self.item.per_user_limit=None;self.db.commit();self.assertIn('successful',self.buy());self.assertIn('successful',self.buy())
    def test_config_roundtrip_legacy_preserves_period(self):
        self.period('weekly');data=extended_snapshot(self.db,1).model_dump();self.assertEqual(data['shop'][0]['per_user_limit_period'],'weekly');data['shop'][0].pop('per_user_limit_period');extended_merge(self.db,1,ExtendedTransfer.model_validate(data));self.db.commit();self.assertEqual(self.item.per_user_limit_period,'weekly');data['shop'][0]['per_user_limit_period']='monthly';extended_merge(self.db,1,ExtendedTransfer.model_validate(data));self.db.commit();self.assertEqual(self.item.per_user_limit_period,'monthly')
        data['shop'][0]['per_user_limit_period']='bad';self.assertRaises(ValidationError,ExtendedTransfer.model_validate,data)
    def test_public_catalog_period(self):
        self.period('weekly');rows=catalog(self.db,self.db.get(Streamer,1));self.assertEqual(rows[0]['per_user_limit_period'],'weekly');self.assertEqual(period_label('weekly'),'per week (UTC)')
    def test_period_helpers(self):
        self.assertIsNone(period_start('lifetime',T));self.assertEqual(period_start('daily',T.astimezone(timezone(timedelta(hours=5,minutes=30)))),T);self.assertEqual(period_start('weekly',T+timedelta(days=6)),T);self.assertEqual(period_start('monthly',T),T.replace(day=1));self.assertRaises(ValueError,period_start,'invalid',T)
