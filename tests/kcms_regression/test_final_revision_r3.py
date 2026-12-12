"""R3 owner-only disclosure, metadata and migration tests (synthetic, offline)."""
import unittest
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace
from datetime import timedelta
from pathlib import Path
from importlib import import_module
from sqlalchemy import create_engine,inspect
from sqlalchemy.orm import Session
from fastapi import FastAPI,HTTPException,Response
from cryptography.fernet import Fernet
from pydantic import SecretStr
import test_predeployment_consolidated as baseline
from test_predeployment_consolidated import owner_api,reg_api,LocalClient,get_db,A,B,G,G2,C,ORIGIN,Pending,Event,User,Streamer,now,confirm_discord
from backend.app.services.registration_indicators import security_metadata,coarse_metadata,discord_metadata

class R3Tests(unittest.TestCase):
    setUp=baseline.ConsolidatedTests.setUp
    tearDown=baseline.ConsolidatedTests.tearDown
    ticket=baseline.ConsolidatedTests.ticket
    pending=baseline.ConsolidatedTests.pending
    def test_coarse_metadata_without_cookie(self):
        self.req.headers['user-agent']='Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/143.0.0.0 Safari/537.36'
        result=security_metadata(self.req,self.s,1,False)
        self.assertIsNone(result['cookie']);self.assertIsNone(result['browser']);self.assertIsNone(result['network'])
        self.assertEqual(result['device'],'desktop');self.assertEqual(result['metadata']['browser'],'Chrome');self.assertEqual(result['metadata']['browser_major_version'],'143')
        self.assertIn('10 or 11',result['metadata']['os_version_reported']);self.assertNotIn('Win64',str(result['metadata']))
        self.req.headers['user-agent']='Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) Version/18.2 Mobile/15E148 Safari/604.1'
        device,data=coarse_metadata(self.req);self.assertEqual(device,'mobile');self.assertEqual(data['operating_system'],'iOS');self.assertEqual(data['browser'],'Safari')
    def test_discord_metadata_identity_bound(self):
        member={'user':{'id':A,'username':'demo'},'joined_at':'2026-12-01T00:00:00+00:00'}
        self.assertEqual(discord_metadata(A,member)['discord_username'],'demo')
        self.assertNotIn('discord_username',discord_metadata(B,member))
        self.assertIn('discord_account_created_at',discord_metadata(A,None))
    def test_one_button_immediate_registration_and_metadata_saved(self):
        app=FastAPI();app.include_router(reg_api.router)
        def db_dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        member={'user':{'id':A,'username':'demo'},'joined_at':'2026-12-01T00:00:00+00:00'}
        with patch.object(reg_api,'get_settings',return_value=self.s),patch.object(reg_api,'membership',new_callable=AsyncMock,return_value=member):
            with LocalClient(app) as client:
                import re
                t=self.ticket();client.get('/community-registration/start',params={'ticket':t});form=client.get('/community-registration/form').text
                self.assertNotIn('type="checkbox"',form);self.assertNotIn('Review registration',form);self.assertNotIn('Optional privacy settings',form);self.assertEqual(form.count('type="submit"'),1)
                proof=re.search(r'name="form_proof" value="([^\"]+)"',form).group(1)
                payload={'kick':'k','rainbet':'r','form_proof':proof}
                res=client.post('/community-registration/complete',data=payload,headers={'origin':'null','user-agent':'Mozilla Windows Chrome/143.0'});self.assertEqual(res.status_code,200)
                self.assertEqual(self.db.query(User).count(),1);self.assertIn('completed successfully',res.text);self.assertEqual(self.db.query(Pending).one().stage,'consumed')
                event=self.db.query(Event).one();self.assertEqual(event.security_metadata['browser'],'Chrome');self.assertEqual(event.security_metadata['discord_username'],'demo');self.assertIsNone(event.browser_match);self.assertIsNone(self.db.query(Pending).one().pending_metadata)
    def test_direct_registration_replay_membership_and_no_recognition_cookie(self):
        import re
        from backend.app.services.registration_indicators import cookie_name
        from backend.app.services.community_registration import RegistrationError, COOKIE
        app=FastAPI();app.include_router(reg_api.router)
        def db_dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        self.s.COMMUNITY_REGISTRATION_IP_ENABLED=True
        self.s.COMMUNITY_REGISTRATION_IP_KEY=SecretStr(Fernet.generate_key().decode())
        with patch.object(reg_api,'get_settings',return_value=self.s),patch.object(reg_api,'membership',new_callable=AsyncMock) as membership:
            with LocalClient(app) as client:
                t=self.ticket();self.assertEqual(client.get('/community-registration/start',params={'ticket':t}).status_code,303)
                self.assertEqual(client.get('/community-registration/start',params={'ticket':t}).status_code,400)
                form=client.get('/community-registration/form').text
                proof=re.search(r'name="form_proof" value="([^"\n]+)"',form).group(1)
                payload={'kick':'Example','rainbet':'ExampleRain','form_proof':proof}
                session_token=client.cookies[COOKIE]
                client.cookies[cookie_name(1)]='a'*43
                self.assertEqual(client.post('/community-registration/complete',data={**payload,'recognition':'yes'},headers={'origin':ORIGIN}).status_code,400)
                membership.side_effect=RegistrationError('Membership unavailable')
                self.assertEqual(client.post('/community-registration/complete',data=payload,headers={'origin':ORIGIN}).status_code,400)
                self.assertEqual(self.db.query(User).count(),0)
                membership.side_effect=None;membership.return_value={'user':{'id':A,'username':'demo'},'joined_at':'2026-12-01T00:00:00Z'}
                res=client.post('/community-registration/complete',data=payload,headers={'origin':'null','user-agent':'Mozilla Android 14 Mobile Chrome/143.0'})
                self.assertIn('completed successfully',res.text)
                self.assertNotIn(COOKIE,client.cookies);self.assertNotIn(cookie_name(1),client.cookies)
                event=self.db.query(Event).one();self.assertEqual(event.device_category,'mobile');self.assertEqual(event.security_metadata['operating_system'],'Android');self.assertIsNone(event.browser_match);self.assertIsNotNone(event.network_match);self.assertIsNotNone(event.encrypted_ip)
                client.cookies[COOKIE]=session_token
                self.assertEqual(client.post('/community-registration/complete',data=payload,headers={'origin':ORIGIN}).status_code,400)
                self.assertEqual(self.db.query(User).count(),1)
                with self.assertRaises(RegistrationError):self.ticket()
                self.db.rollback()
                t=self.ticket(B);client.get('/community-registration/start',params={'ticket':t});form=client.get('/community-registration/form').text
                payload['form_proof']=re.search(r'name="form_proof" value="([^"\n]+)"',form).group(1)
                membership.return_value={'user':{'id':B,'username':'demo2'}}
                self.assertIn('admin review',client.post('/community-registration/complete',data=payload,headers={'origin':ORIGIN}).text)
                self.assertEqual(self.db.query(User).filter_by(discord_id=B).one().status,'review')
    def test_direct_registration_expiry_and_suspension(self):
        import re
        app=FastAPI();app.include_router(reg_api.router)
        def db_dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        with patch.object(reg_api,'get_settings',return_value=self.s),patch.object(reg_api,'membership',new_callable=AsyncMock):
            with LocalClient(app) as client:
                for expire in (True,False):
                    t=self.ticket();client.get('/community-registration/start',params={'ticket':t});form=client.get('/community-registration/form').text
                    proof=re.search(r'name="form_proof" value="([^"\n]+)"',form).group(1)
                    if expire:self.db.query(Pending).filter_by(stage='bot_form').one().expires_at=now()-timedelta(seconds=1)
                    else:self.db.get(Streamer,1).is_active=False
                    self.db.commit()
                    result=client.post('/community-registration/complete',data={'kick':'k','rainbet':'r','form_proof':proof},headers={'origin':ORIGIN})
                    self.assertEqual(result.status_code,400);self.assertEqual(self.db.query(User).count(),0)
                    self.db.rollback()
    def test_every_member_including_legacy_and_expired(self):
        confirm_discord(self.db,self.pending(),G,A,self.s)
        self.db.query(Event).one().created_at=now()-timedelta(days=31)
        self.db.add_all([User(streamer_id=1,discord_id=B,kick_username='legacy',rainbet_username='legacy'),User(streamer_id=2,discord_id=C,kick_username='other',rainbet_username='other')]);self.db.commit()
        rows=owner_api.intelligence(1,0,50,self.db,self.owner)['records'];self.assertEqual(len(rows),2);self.assertEqual(sum(r['id'] is not None for r in rows),1);self.assertTrue(all(r['browser_matches']==0 for r in rows))
        selected=next(r for r in rows if r['kick_username']=='legacy');self.assertEqual(owner_api.intelligence(1,0,50,self.db,self.owner,search='legacy')['total'],1)
        result=owner_api.member_details(selected['member_id'],Response(),1,self.db,self.owner);self.assertIsNone(result['browser']);self.assertIn('discord_account_created_at',result)
        with self.assertRaises(HTTPException):owner_api.member_details(selected['member_id'],Response(),2,self.db,self.owner)
    def test_metadata_details_mask_and_audited_ip_reveal(self):
        self.s.COMMUNITY_REGISTRATION_IP_ENABLED=True;self.s.COMMUNITY_REGISTRATION_IP_KEY=SecretStr(Fernet.generate_key().decode())
        t=self.pending(browser='protected-hash',network='network-hash');confirm_discord(self.db,t,G,A,self.s)
        e=self.db.query(Event).one();e.security_metadata={'browser':'Chrome','operating_system':'Windows','raw_cookie':'never-return'};e.encrypted_ip=Fernet(self.s.COMMUNITY_REGISTRATION_IP_KEY.get_secret_value().encode()).encrypt(b'8.8.8.8').decode();self.db.commit();mid=e.user_id
        with patch.object(owner_api,'get_settings',return_value=self.s):
            out=owner_api.member_details(mid,Response(),1,self.db,self.owner);self.assertEqual(out['browser'],'Chrome');self.assertEqual(out['ip_masked'],'8.8.8.0/24');self.assertNotIn('8.8.8.8',str(out));self.assertNotIn('protected-hash',str(out));self.assertNotIn('never-return',str(out))
            with patch.object(owner_api,'verify_password',return_value=False):
                with self.assertRaises(HTTPException):owner_api.reveal_member_ip(mid,SimpleNamespace(password='wrong'),Response(),1,self.db,self.owner)
            with patch.object(owner_api,'verify_password',return_value=True):
                self.assertEqual(owner_api.reveal_member_ip(mid,SimpleNamespace(password='test'),Response(),1,self.db,self.owner)['ip'],'8.8.8.8')
    def test_notes_tenant_and_retention(self):
        confirm_discord(self.db,self.pending(),G,A,self.s);mid=self.db.query(User).one().id
        owner_api.add_member_note(mid,owner_api.InvestigationNote(note='Review evidence'),Response(),1,self.db,self.owner)
        with self.assertRaises(HTTPException):owner_api.add_member_note(mid,owner_api.InvestigationNote(note='forged'),Response(),2,self.db,self.owner)
        self.assertEqual(owner_api.member_details(mid,Response(),1,self.db,self.owner)['notes'][0]['note'],'Review evidence')
        self.db.query(Event).filter_by(event_type='owner_note').one().created_at=now()-timedelta(days=31);self.db.commit()
        self.assertEqual(owner_api.member_details(mid,Response(),1,self.db,self.owner)['notes'][0]['note'],'Review evidence')
    def test_configured_disclosed_one_button_recognition_and_long_retention(self):
        import re
        from backend.app.services.registration_indicators import cookie_name
        from backend.app.services.community_registration import cleanup
        self.s.COMMUNITY_REGISTRATION_BROWSER_RECOGNITION_ENABLED=True
        app=FastAPI();app.include_router(reg_api.router)
        def db_dep():
            with Session(self.engine,autoflush=False) as db:yield db
        app.dependency_overrides[get_db]=db_dep
        with patch.object(reg_api,'get_settings',return_value=self.s),patch.object(reg_api,'membership',new_callable=AsyncMock) as membership:
            with LocalClient(app) as client:
                for who,name in ((A,'alpha'),(B,'beta')):
                    membership.return_value={'user':{'id':who,'username':name}}
                    client.get('/community-registration/start',params={'ticket':self.ticket(who)})
                    form=client.get('/community-registration/form').text
                    self.assertEqual(form.count('type="submit"'),1);self.assertIn('browser recognition cookie',form)
                    self.assertIn('365 days',client.get('/community-registration/privacy').text)
                    proof=re.search(r'name="form_proof" value="([^"]+)"',form).group(1)
                    result=client.post('/community-registration/complete',data={'kick':name,'rainbet':name,'form_proof':proof},headers={'origin':'null','user-agent':'Mozilla Windows Chrome/143.0'})
                    self.assertIn('completed successfully',result.text);self.assertIn(cookie_name(1),client.cookies)
                    if who==A:
                        old=self.db.query(Event).one();old.created_at=now()-timedelta(days=90);self.db.commit();cleanup(self.db)
                events=self.db.query(Event).order_by(Event.id).all();self.assertEqual(len(events),2)
                self.assertTrue(events[0].browser_match);self.assertEqual(events[0].browser_match,events[1].browser_match)
                rows=owner_api.intelligence(1,0,50,self.db,self.owner)['records'];self.assertTrue(all(r['browser_matches']==1 for r in rows))
                matches=owner_api.match_details(events[0].id,1,self.db,self.owner)['records'];self.assertEqual(len(matches),1);self.assertTrue(matches[0]['browser_match'])
                self.assertNotIn(events[0].browser_match,str(rows));self.assertNotIn(client.cookies[cookie_name(1)],str(rows))
                self.assertEqual(owner_api.member_details(events[0].user_id,Response(),1,self.db,self.owner)['browser'], 'Chrome')
                # Same browser with another tenant must not receive the first tenant's match.
                membership.return_value={'user':{'id':C,'username':'gamma'}}
                client.get('/community-registration/start',params={'ticket':self.ticket(C,G2)})
                form=client.get('/community-registration/form').text
                proof=re.search(r'name="form_proof" value="([^"]+)"',form).group(1)
                client.post('/community-registration/complete',data={'kick':'gamma','rainbet':'gamma','form_proof':proof},headers={'origin':ORIGIN})
                self.assertEqual(owner_api.intelligence(2,0,50,self.db,self.owner)['records'][0]['browser_matches'],0)
    def test_cleanup_and_manual_maintenance_keep_active_intelligence(self):
        from backend.app.services.community_registration import cleanup
        confirm_discord(self.db,self.pending(browser='a'*64),G,A,self.s)
        confirm_discord(self.db,self.pending(B,kick='other',rain='other',browser='a'*64),G,B,self.s)
        first,second=self.db.query(Event).order_by(Event.id).all()
        self.db.add(Event(streamer_id=1,event_type='vpn_check_clear',created_at=now()-timedelta(days=40)))
        first.created_at=now()-timedelta(days=400);second.created_at=now()-timedelta(days=50)
        self.db.commit();cleanup(self.db)
        self.assertEqual(self.db.query(Event).count(),2)
        owner_api.add_member_note(first.user_id,owner_api.InvestigationNote(note='reviewed'),Response(),1,self.db,self.owner)
        self.db.query(Event).filter_by(event_type='owner_note').one().created_at=now()-timedelta(days=90);self.db.commit()
        with patch.object(owner_api,'verify_password',return_value=True):
            self.assertEqual(owner_api.purge_expired(SimpleNamespace(password='test'),self.db,self.owner)['events_removed'],0)
        self.assertEqual(len(owner_api.member_details(first.user_id,Response(),1,self.db,self.owner)['notes']),1)
        self.assertEqual(owner_api.intelligence(1,0,50,self.db,self.owner)['records'][0]['browser_matches'],1)
        # Legacy rows already marked deleted must be purged without touching the other member.
        self.db.get(User,first.user_id).status='deleted';self.db.commit();cleanup(self.db)
        self.assertEqual(self.db.query(Event).count(),1);self.assertEqual(self.db.query(Event).one().user_id,second.user_id)
        self.assertEqual(owner_api.intelligence(1,0,50,self.db,self.owner)['records'][0]['browser_matches'],0)
    def test_operational_views_keep_balances_and_unsettled_history(self):
        from datetime import datetime,timezone
        from backend.app.models.points_account import PointsAccount
        from backend.app.models.points_transaction import PointsTransaction
        from backend.app.models.shop_item import ShopItem
        from backend.app.models.shop_purchase import ShopPurchase
        from backend.app.models.bonus_hunt import BonusHunt
        from backend.app.models.hunt_prediction import HuntPrediction
        from backend.app.models.tournament import Tournament
        from backend.app.models.tournament_participant import TournamentParticipant
        from backend.app.api import points_shop,bonus_hunts,tournaments,audit_logs
        for model in (PointsAccount,PointsTransaction,ShopItem,ShopPurchase,BonusHunt,HuntPrediction,Tournament,TournamentParticipant): model.__table__.create(self.engine)
        old=now()-timedelta(days=31); recent=now()-timedelta(days=29)
        self.db.add(User(id=1,streamer_id=1,discord_id=A,kick_username='k',rainbet_username='r'))
        self.db.flush()
        self.db.add(PointsAccount(streamer_id=1,user_id=1,balance=70,lifetime_earned=100,lifetime_spent=30))
        self.db.add_all([PointsTransaction(streamer_id=1,user_id=1,amount=100,transaction_type='admin_adjustment',created_at=old),PointsTransaction(streamer_id=1,user_id=1,amount=-30,transaction_type='admin_adjustment',created_at=recent)])
        self.db.add(ShopItem(id=1,streamer_id=1,name='item',price=10,inventory=10))
        self.db.flush()
        for i,status,when in ((1,'fulfilled',old),(2,'fulfilled',recent),(3,'pending',old),(4,'refunded',old)):
            self.db.add(ShopPurchase(id=i,streamer_id=1,user_id=1,shop_item_id=1,unit_price=10,total_price=10,status=status,purchased_at=old,fulfilled_at=when if status=='fulfilled' else None,refunded_at=when if status=='refunded' else None))
        for i,status,when in ((1,'completed',old),(2,'completed',old),(3,'completed',recent),(4,'active',None),(5,'completed',old)):
            self.db.add(BonusHunt(id=i,streamer_id=1,title='hunt',starting_balance=100,current_balance=100,status=status,completed_at=when,settings={}))
        self.db.flush()
        self.db.add_all([HuntPrediction(streamer_id=1,hunt_id=2,guild_id=G,channel_id=G,status='closed'),HuntPrediction(streamer_id=1,hunt_id=5,guild_id=G,channel_id=G,status='settled',settled_at=old,results_announced_at=old)])
        for i,status,when in ((1,'completed',old),(2,'completed',recent),(3,'active',None),(4,'closed',old)):
            self.db.add(Tournament(id=i,streamer_id=1,title='tournament',status=status,completed_at=when,tournament_settings={}))
        self.db.add_all([baseline.owner_api.AuditLog(streamer_id=1,action='member_deleted',created_at=old),baseline.owner_api.AuditLog(streamer_id=1,action='member_added',created_at=recent)])
        self.db.commit(); account=SimpleNamespace(streamer_id=1,role='owner')
        tx=points_shop.get_member_transactions(1,account,self.db)['transactions'];self.assertEqual([r['amount'] for r in tx],[-30])
        self.assertEqual(self.db.query(PointsTransaction).count(),2);self.assertEqual(self.db.query(PointsAccount).one().balance,70)
        self.assertEqual({r['id'] for r in points_shop.get_shop_purchases(None,account,self.db)['purchases']},{2,3});self.assertEqual(self.db.query(ShopPurchase).count(),4)
        self.assertEqual({r['id'] for r in bonus_hunts.list_hunts(account,self.db)['hunts']},{2,3,4});self.assertEqual(self.db.query(BonusHunt).count(),5)
        self.assertEqual({r['id'] for r in tournaments.list_all(account,self.db)['tournaments']},{2,3});self.assertEqual(self.db.query(Tournament).count(),4)
        self.assertEqual(len(audit_logs.streamer_audit_history(100,False,account,self.db)['audit_logs']),1)
        self.assertEqual(len(audit_logs.platform_audit_history(1,100,self.owner,self.db)['audit_logs']),2)
    def test_additive_metadata_migration(self):
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        engine=create_engine('sqlite://')
        for m in (Streamer,User):m.__table__.create(engine)
        with engine.begin() as conn:
            with Operations.context(MigrationContext.configure(conn)):
                for mod in ('b36b01f2b391_community_registration','d41a01f2b398_registration_confirmation','d42a01f2b399_registration_metadata'):
                    import_module('backend.alembic.versions.'+mod).upgrade()
                self.assertIn('pending_metadata',{c['name'] for c in inspect(conn).get_columns('community_registration_sessions')});self.assertIn('security_metadata',{c['name'] for c in inspect(conn).get_columns('community_registration_events')})
        engine.dispose()
    def test_owner_only_ui_scope(self):
        root=Path(__file__).resolve().parents[2]
        css=(root/'dashboard/src/ui-consistency.css').read_text().split('/* R3: Owner workspace only.')[1]
        self.assertTrue(all('.kcms-mode-platform' in line for line in css.splitlines() if line.startswith(':root') or line.startswith('@media')))
        bot=(root/'discord_bot/bot.py').read_text();self.assertNotIn('class WebRegistrationReview',bot);self.assertNotIn('class WebRegistrationConfirm',bot);self.assertNotIn('Confirm registration',bot);self.assertIn('label="Open registration"',bot)
        ui=(root/'dashboard/src/components/OwnerDatabase.tsx').read_text();self.assertIn('View member details',ui);self.assertIn('showModal()',ui)
if __name__=='__main__':unittest.main(verbosity=2)
