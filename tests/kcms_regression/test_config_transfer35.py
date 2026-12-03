import unittest
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from pydantic import ValidationError
from backend.app.models.streamer import Streamer
from backend.app.models.system_setting import SystemSetting
from backend.app.models.chat_command import ChatCommand
from backend.app.models.shop_item import ShopItem
from backend.app.models.slot_queue import StreamerChatSettings
from backend.app.services.config_transfer import Transfer, snapshot, apply_merge, preview_token, changes
from backend.app.services.economy_rewards import EconomyRules

class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://')
        for m in (Streamer,SystemSetting,ChatCommand,ShopItem,StreamerChatSettings): m.__table__.create(self.engine)
        self.db=Session(self.engine,autoflush=False)
        self.db.add_all([Streamer(id=1,name='A',slug='a'),Streamer(id=2,name='B',slug='b')]); self.db.commit()
    def tearDown(self): self.db.close(); self.engine.dispose()
    def data(self): return snapshot(self.db,1).model_dump()
    def test_allowlist(self):
        self.db.add(SystemSetting(streamer_id=1,category='private',key='token',value='sensitive')); self.db.commit()
        self.assertNotIn('sensitive',snapshot(self.db,1).model_dump_json())
        self.assertEqual(set(self.data()),{'schema_version','economy','builtins','commands'})
    def test_invalid_fields(self):
        for key,value in [('schema_version',2),('token','secret')]:
            d=self.data();d[key]=value
            with self.assertRaises(ValidationError): Transfer.model_validate(d)
    def test_preview_rollback(self):
        before=snapshot(self.db,1); d=self.data();d['economy']['chat_points']=12; incoming=Transfer.model_validate(d)
        with self.db.begin_nested() as trial:
            apply_merge(self.db,1,incoming); self.assertTrue(changes(before,snapshot(self.db,1))['economy_changed']);trial.rollback()
        self.assertEqual(snapshot(self.db,1),before)
    def test_merge_tenant(self):
        d=self.data();d['commands']=[{'name':'!hello','response':'hello'}];d['economy']['daily_points']=10
        incoming=Transfer.model_validate(d);apply_merge(self.db,1,incoming);self.db.commit()
        self.assertEqual(snapshot(self.db,1).commands[0].name,'!hello');self.assertEqual(snapshot(self.db,2).commands,[])
        self.assertEqual(snapshot(self.db,2).economy,EconomyRules())
        d['commands']=[];apply_merge(self.db,1,Transfer.model_validate(d));self.db.commit();self.assertEqual(len(snapshot(self.db,1).commands),1)
    def test_invalid_conflict_rollback(self):
        before=snapshot(self.db,1);d=self.data();d['economy']['chat_points']=42;d['commands']=[{'name':'!points','response':'bad'}]
        from fastapi import HTTPException
        with self.assertRaises(HTTPException): apply_merge(self.db,1,Transfer.model_validate(d))
        self.db.rollback();self.assertEqual(snapshot(self.db,1),before)
    def test_token_binding(self):
        a=snapshot(self.db,1);d=self.data();d['economy']['chat_points']=9;b=Transfer.model_validate(d)
        self.assertNotEqual(preview_token(1,a,b),preview_token(2,a,b));self.assertNotEqual(preview_token(1,a,b),preview_token(1,b,b));self.assertNotEqual(preview_token(1,a,b),preview_token(1,a,a))
    def test_duplicate_commands(self):
        d=self.data();d['commands']=[{'name':'!hello','response':'a'},{'name':'hello','response':'b'}]
        with self.assertRaises(ValueError): apply_merge(self.db,1,Transfer.model_validate(d))
    def test_missing_builtin(self):
        d=self.data();d['builtins'].pop('slot')
        with self.assertRaises(ValueError): apply_merge(self.db,1,Transfer.model_validate(d))
