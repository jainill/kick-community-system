import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from pydantic import ValidationError
from backend.app.models.streamer import Streamer
from backend.app.models.system_setting import SystemSetting
from backend.app.models.chat_command import ChatCommand
from backend.app.models.shop_item import ShopItem
from backend.app.models.slot_queue import StreamerChatSettings
from backend.app.models.discord_notification import DiscordNotification
from backend.app.services.config_transfer import snapshot, preview_token
from backend.app.services.config_transfer_extended import ExtendedTransfer, extended_snapshot, extended_merge, extended_changes

class ExtendedConfigTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://')
        for m in (Streamer,SystemSetting,ChatCommand,ShopItem,StreamerChatSettings,DiscordNotification): m.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.db.add_all([Streamer(id=1,name='A',slug='a'),Streamer(id=2,name='B',slug='b')]);self.db.commit()
    def tearDown(self): self.db.close();self.engine.dispose()
    def data(self): return extended_snapshot(self.db,1).model_dump()
    def apply(self,data): extended_merge(self.db,1,ExtendedTransfer.model_validate(data)); self.db.commit()
    def test_v1_compatible(self):
        d=snapshot(self.db,1).model_dump();d['economy']['daily_points']=10;self.apply(d)
        self.assertEqual(self.data()['economy']['daily_points'],10)
    def test_shop_stock_preserved(self):
        self.db.add(ShopItem(streamer_id=1,name='Existing',price=5,inventory=3,enabled=True,options={'internal':'private'}));self.db.commit()
        d=self.data();self.assertNotIn('inventory',d['shop'][0]);self.assertNotIn('options',d['shop'][0]);d['shop'][0]['price']=10;d['shop'].append({'name':'New','price':20});self.apply(d)
        old=self.db.query(ShopItem).filter_by(name='Existing').one();new=self.db.query(ShopItem).filter_by(name='New').one()
        self.assertEqual((old.price,old.inventory,old.options),(10,3,{'internal':'private'}));self.assertEqual((new.inventory,new.enabled),(0,False))
    def test_destinations_preserved_and_excluded(self):
        self.db.add(DiscordNotification(streamer_id=1,event_type='slot_request',guild_id='123456789012345678',channel_id='987654321012345678',message_template='Old',enabled=True));self.db.commit()
        d=self.data();self.assertNotIn('987654321012345678',str(d));d['notifications']['slot']='New';self.apply(d)
        r=self.db.query(DiscordNotification).one();self.assertEqual((r.channel_id,r.enabled,r.message_template),('987654321012345678',True,'New'))
    def test_new_templates_disabled(self):
        d=self.data();d['notifications']['giveaway']='Winner {winner}';d['notifications']['prediction']='{balance_winners} {highest_x_winners}';self.apply(d)
        r=self.db.query(DiscordNotification).one();self.assertEqual((r.enabled,r.channel_id),(False,''));self.assertEqual(self.data()['notifications']['giveaway'],'Winner {winner}')
    def test_bad_prediction(self):
        d=self.data();d['notifications']['prediction']='Missing variables'
        with self.assertRaises(ValueError): extended_merge(self.db,1,ExtendedTransfer.model_validate(d))
    def test_preview_rollback(self):
        before=extended_snapshot(self.db,1);d=self.data();d['slot_cooldown_minutes']=10;d['shop']=[{'name':'A','price':3}]
        with self.db.begin_nested() as trial:
            extended_merge(self.db,1,ExtendedTransfer.model_validate(d));after=extended_snapshot(self.db,1)
            self.assertTrue(extended_changes(before,after)['slot_settings_changed']);self.assertEqual(extended_changes(before,after)['shop_added'],['A']);trial.rollback()
        self.assertEqual(extended_snapshot(self.db,1),before)
    def test_tenant_isolation(self):
        d=self.data();d['shop']=[{'name':'A','price':3}];d['slot_cooldown_minutes']=15;self.apply(d)
        self.assertEqual(extended_snapshot(self.db,2).shop,[]);self.assertEqual(extended_snapshot(self.db,2).slot_cooldown_minutes,60)
    def test_strict_extra_rejected(self):
        d=self.data();d['shop']=[{'name':'A','price':3,'inventory':999}]
        with self.assertRaises(ValidationError): ExtendedTransfer.model_validate(d)
    def test_stale_preview(self):
        before=extended_snapshot(self.db,1);d=self.data();d['slot_cooldown_minutes']=10;incoming=ExtendedTransfer.model_validate(d);token=preview_token(1,before,incoming);self.apply(d)
        self.assertNotEqual(token,preview_token(1,extended_snapshot(self.db,1),incoming))
    def test_shop_conflict(self):
        d=self.data();d['shop']=[{'name':'A','price':3,'purchase_command':'!points'}]
        with self.assertRaises(ValueError): extended_merge(self.db,1,ExtendedTransfer.model_validate(d))
    def test_unmatched_shop_retained(self):
        self.db.add(ShopItem(streamer_id=1,name='Keep',price=5,inventory=3,enabled=True));self.db.commit();d=self.data();d['shop']=[];self.apply(d);self.assertEqual(len(self.data()['shop']),1)
