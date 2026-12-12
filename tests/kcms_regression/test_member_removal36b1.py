import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.audit_log import AuditLog
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.shop_item import ShopItem
from backend.app.models.shop_purchase import ShopPurchase
from backend.app.models.slot_queue import SlotRequest, SlotCooldown
from backend.app.models.community_registration import CommunityRegistrationSession, CommunityRegistrationEvent
from backend.app.models.bonus_hunt import BonusHunt
from backend.app.models.hunt_prediction import HuntPrediction, HuntPredictionGuess
from backend.app.services.member_removal import remove_member, MemberRemovalError
from backend.app.services.community_registration import issue, session, rotate, finish, RegistrationError, digest
from backend.app.services.community_points_service import get_user_points, get_leaderboard
from backend.app.services.kick_command_service import handle_signup
from backend.app.services.platform_community_export import export_registered_members

A = '100000000000000001'
B = '100000000000000002'
G = '200000000000000001'


class MemberRemovalTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        @event.listens_for(self.engine, 'connect')
        def fk(dbapi, record):
            dbapi.execute('PRAGMA foreign_keys=ON')
        for model in (Streamer, User, PlatformAccount, AuditLog, PointsAccount, PointsTransaction, ShopItem,
                      ShopPurchase, SlotRequest, SlotCooldown, CommunityRegistrationSession,
                      CommunityRegistrationEvent, BonusHunt, HuntPrediction, HuntPredictionGuess):
            model.__table__.create(self.engine)
        self.db = Session(self.engine, autoflush=False)
        self.now = datetime.now(timezone.utc)
        self.db.add_all([Streamer(id=1,name='A',slug='a',discord_guild_id=G), Streamer(id=2,name='B',slug='b')]);self.db.flush()
        self.db.add(PlatformAccount(id=1,username='owner',password_hash='test'));self.db.flush()
        self.db.add_all([User(id=1,streamer_id=1,discord_id=A,kick_username='alpha',rainbet_username='ra',kick_user_id='101',created_at=self.now-timedelta(days=1)),
                         User(id=2,streamer_id=1,discord_id=B,kick_username='beta',rainbet_username='rb'),
                         User(id=3,streamer_id=2,discord_id=A,kick_username='alpha',rainbet_username='ra',kick_user_id='101')]);self.db.flush()
        self.db.add_all([PointsAccount(streamer_id=t,user_id=u,balance=p,lifetime_earned=p,lifetime_spent=0) for t,u,p in [(1,1,50),(1,2,70),(2,3,90)]])
        self.db.add(PointsTransaction(streamer_id=1,user_id=1,amount=50,transaction_type='admin_adjustment'))
        self.db.add_all([SlotRequest(id=i,streamer_id=t,user_id=u,kick_username='name',slot_name='slot',status=s) for i,t,u,s in [(1,1,1,'pending'),(2,1,2,'pending'),(3,1,1,'completed'),(4,2,3,'pending')]])
        self.db.add_all([SlotCooldown(streamer_id=t,user_id=u,last_request_at=self.now) for t,u in [(1,1),(1,2),(2,3)]])
        self.db.add(ShopItem(id=1,streamer_id=1,name='item',price=10,inventory=5));self.db.flush()
        self.db.add(ShopPurchase(id=1,streamer_id=1,user_id=1,shop_item_id=1,unit_price=10,total_price=10,status='fulfilled'))
        self.db.add_all([CommunityRegistrationEvent(streamer_id=1,user_id=1,event_type='registration_completed',browser_match='a'*64,security_metadata={'browser':'Chrome'},created_at=self.now),CommunityRegistrationEvent(streamer_id=1,user_id=1,event_type='owner_note',security_metadata={'note':'private'},created_at=self.now),CommunityRegistrationEvent(streamer_id=2,user_id=3,event_type='registration_completed',browser_match='b'*64,created_at=self.now)])
        self.db.commit()
        self.account=SimpleNamespace(streamer_id=1,role='owner')
    def tearDown(self): self.db.close(); self.engine.dispose()
    def remove(self):
        result=remove_member(self.db,1,1,'owner'); self.db.commit();return result
    def balances(self): return {r.user_id:r.balance for r in self.db.query(PointsAccount)}
    def queue(self): return {r.id:r.status for r in self.db.query(SlotRequest)}
    def test_scoped_removal_preserves_history(self):
        result=self.remove(); self.assertEqual((result['points_retired'],result['pending_slot_requests_removed']),(50,1))
        self.assertEqual(self.balances(),{1:0,2:70,3:90}); self.assertEqual(self.queue(),{1:'removed',2:'pending',3:'completed',4:'pending'})
        self.assertEqual({r.user_id for r in self.db.query(SlotCooldown)},{2,3})
        old=self.db.get(User,1);self.assertEqual((old.status,old.archived_discord_id,old.kick_username,old.rainbet_username),('deleted',A,'alpha','ra'));self.assertIsNone(old.kick_user_id)
        self.assertEqual(self.db.get(User,3).discord_id,A);self.assertEqual(self.db.get(ShopPurchase,1).status,'fulfilled');self.assertEqual(self.db.get(ShopItem,1).inventory,5)
        self.assertEqual(self.db.query(CommunityRegistrationEvent).filter_by(streamer_id=1,user_id=1).count(),0);self.assertEqual(self.db.query(CommunityRegistrationEvent).one().user_id,3)
        self.assertEqual([r.amount for r in self.db.query(PointsTransaction).order_by(PointsTransaction.id)],[50,-50]);self.assertEqual(self.db.query(AuditLog).one().action,'member_deleted')
    def test_cross_tenant_and_repeat_denied(self):
        with self.assertRaises(MemberRemovalError) as err:remove_member(self.db,1,3,'admin')
        self.assertEqual(err.exception.status_code,404);self.db.rollback();self.assertEqual(self.balances(),{1:50,2:70,3:90})
        self.remove()
        with self.assertRaises(MemberRemovalError):remove_member(self.db,1,1,'owner')
        self.db.rollback();self.assertEqual(self.db.query(PointsTransaction).count(),2)
    def test_pending_purchase_blocks_without_mutations(self):
        self.db.get(ShopPurchase,1).status='pending';self.db.commit()
        with self.assertRaises(MemberRemovalError):remove_member(self.db,1,1,'owner')
        self.db.rollback();self.assertEqual(self.balances(),{1:50,2:70,3:90});self.assertEqual(self.queue()[1],'pending');self.assertEqual(self.db.get(User,1).status,'approved');self.assertEqual(self.db.query(AuditLog).count(),0)
    def test_atomic_rollback(self):
        remove_member(self.db,1,1,'owner');self.db.rollback();self.assertEqual(self.balances(),{1:50,2:70,3:90});self.assertEqual(self.queue()[1],'pending');self.assertEqual(self.db.get(User,1).discord_id,A);self.assertEqual(self.db.query(AuditLog).count(),0)
    def test_fresh_registration_and_old_ticket_denial(self):
        self.db.add(CommunityRegistrationSession(streamer_id=1,guild_id=G,discord_id=A,token_hash=digest('old'),stage='verified',created_at=self.now-timedelta(minutes=1),expires_at=self.now+timedelta(minutes=10)));self.db.commit()
        self.remove()
        with self.assertRaises(RegistrationError): session(self.db,'old','verified')
        self.db.rollback()
        s=SimpleNamespace(COMMUNITY_REGISTRATION_ORIGIN='https://register.example.test',COMMUNITY_REGISTRATION_IP_ENABLED=False,COMMUNITY_REGISTRATION_IP_KEY=None,DISCORD_CLIENT_ID='client',DISCORD_CLIENT_SECRET='test',get_discord_bot_token=lambda:'bot')
        ticket=parse_qs(urlsplit(issue(self.db,G,A,s)).query)['ticket'][0];row=session(self.db,ticket,'issued');token=rotate(row,'verified');self.db.commit()
        self.assertEqual(finish(self.db,session(self.db,token,'verified'),'alpha','ra',SimpleNamespace(client=None),s),'approved')
        fresh=self.db.query(User).filter_by(streamer_id=1,discord_id=A).one();self.assertNotEqual(fresh.id,1);self.assertEqual(get_user_points(self.db,1,'alpha'),0)
        self.assertEqual(self.balances(),{1:0,2:70,3:90})
        with self.assertRaises(RegistrationError): issue(self.db,G,A,s)
    def test_active_directories_and_signup(self):
        from backend.app.api.users import list_members, update_member, MemberUpdateRequest
        from backend.app.api.owner_control import members, hierarchy
        from fastapi import Response, HTTPException
        self.remove();self.assertIsNone(get_user_points(self.db,1,'alpha'));self.assertEqual([u.id for u,p in get_leaderboard(self.db,1)],[2]);self.assertIn('not registered',handle_signup(self.db,1,'alpha'))
        self.assertEqual([u['id'] for u in list_members(None,None,50,0,self.account,self.db)['members']],[2]);self.assertEqual([u['id'] for u in members(1,Response(),0,50,self.db.get(PlatformAccount,1),self.db)['members']],[2])
        self.assertNotIn('alpha',export_registered_members(self.db,1,self.db.get(PlatformAccount,1)))
        with self.assertRaises(HTTPException) as e: update_member(1,MemberUpdateRequest(status='approved'),self.account,self.db)
        self.assertEqual(e.exception.status_code,404)
    def test_existing_purchase_refund_cannot_revive_balance(self):
        from backend.app.api.points_shop import refund_shop_purchase
        from fastapi import HTTPException
        self.remove()
        with self.assertRaises(HTTPException) as e: refund_shop_purchase(1,self.account,self.db)
        self.assertEqual(e.exception.status_code,409);self.assertEqual(self.balances(),{1:0,2:70,3:90});self.assertEqual(self.db.get(ShopPurchase,1).status,'fulfilled')
    def test_prediction_history_uses_original_profile(self):
        from backend.app.api.hunt_predictions import get_predictions
        self.db.add(BonusHunt(id=1,streamer_id=1,title='hunt'));self.db.flush()
        self.db.add(HuntPrediction(id=1,streamer_id=1,hunt_id=1,guild_id=G,channel_id='1',status='settled',final_balance=50,final_highest_x=20));self.db.flush()
        self.db.add(HuntPredictionGuess(prediction_id=1,streamer_id=1,discord_user_id=A,category='balance',value=50,updated_at=self.now-timedelta(minutes=2)));self.db.commit()
        self.remove();self.db.add(User(streamer_id=1,discord_id=A,kick_username='new-name',rainbet_username='new-rain'));self.db.commit()
        result=get_predictions(1,self.account,self.db);self.assertEqual(result['winners']['balance'][0]['display_name'],'alpha');self.assertEqual(result['winners']['balance'][0]['rainbet_username'],'ra')
    def test_delete_requires_auth_role_and_confirmation(self):
        from backend.app.api.users import router
        from backend.app.api.auth_dependencies import get_current_dashboard_user
        from backend.app.database.dependencies import get_db
        from fastapi import FastAPI
        from test_web_registration36b import LocalClient
        app=FastAPI();app.include_router(router)
        def db_dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        with LocalClient(app) as client:
            self.assertEqual(client.request('DELETE','/users/1',params={'confirm':'true'}).status_code,401)
            app.dependency_overrides[get_current_dashboard_user]=lambda:SimpleNamespace(streamer_id=1,role='moderator')
            self.assertEqual(client.request('DELETE','/users/1',params={'confirm':'true'}).status_code,403)
            app.dependency_overrides[get_current_dashboard_user]=lambda:self.account
            self.assertEqual(client.request('DELETE','/users/1').status_code,400)
            self.assertEqual(client.request('DELETE','/users/3',params={'confirm':'true'}).status_code,404)
            self.assertEqual(client.request('DELETE','/users/1',params={'confirm':'true'}).status_code,200)
        self.db.expire_all();self.assertEqual(self.balances(),{1:0,2:70,3:90})
    def test_migration_is_additive_and_downgrade_guard(self):
        from importlib import import_module
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from sqlalchemy import text, inspect
        engine=create_engine('sqlite://')
        mod=import_module('backend.alembic.versions.b36b11f2b392_member_archive')
        with engine.begin() as conn:
            conn.execute(text('CREATE TABLE users (id INTEGER PRIMARY KEY, streamer_id INTEGER, discord_id VARCHAR(32))'))
            conn.execute(text("INSERT INTO users VALUES (1,1,'original')"))
            with Operations.context(MigrationContext.configure(conn)):
                mod.upgrade();self.assertIn('archived_at',[c['name'] for c in inspect(conn).get_columns('users')]);self.assertEqual(conn.execute(text('SELECT discord_id FROM users')).scalar(),'original')
                conn.execute(text("UPDATE users SET archived_at='2026-12-03'"))
                with self.assertRaises(RuntimeError):mod.downgrade()
                conn.execute(text('UPDATE users SET archived_at=NULL'));mod.downgrade()
                self.assertNotIn('archived_at',[c['name'] for c in inspect(conn).get_columns('users')])
        engine.dispose()
