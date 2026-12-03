import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.services.discord_member_points import member_points_view
from backend.app.services.community_points_service import get_user_rank

class MemberTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        for model in (Streamer, User, PointsAccount):
            model.__table__.create(self.engine)
        self.db = Session(self.engine)
        self.db.add_all([Streamer(id=1,name='A',slug='a',discord_guild_id='11',is_active=True),Streamer(id=2,name='B',slug='b',discord_guild_id='22',is_active=True),Streamer(id=3,name='C',slug='c',discord_guild_id='33',is_active=False)])
        self.db.add_all([User(id=i,streamer_id=t,discord_id=d,kick_username=k,rainbet_username='private'+str(i),status=s) for i,t,d,k,s in [(1,1,'101','alpha','approved'),(2,1,'102','beta','approved'),(3,1,'103','zero','approved'),(4,1,'104','review','review'),(5,2,'101','other','approved'),(6,1,'106','tie','approved')]])
        self.db.add_all([PointsAccount(streamer_id=t,user_id=i,balance=b) for t,i,b in [(1,1,10),(1,2,20),(1,4,999),(2,5,888),(1,6,10)]])
        self.db.commit()
    def tearDown(self):
        self.db.close(); self.engine.dispose()
    def view(self, action, guild='11', member='101'):
        return member_points_view(self.db,guild,member,action)
    def test_balance(self): self.assertIn('10 points',self.view('points'))
    def test_rank(self): self.assertIn(f'#{get_user_rank(self.db,1,"alpha")[0]}',self.view('rank'))
    def test_tie(self): self.assertIn('#2',self.view('rank',member='106'))
    def test_zero(self): self.assertIn('0 points',self.view('points',member='103'))
    def test_other_tenant(self): self.assertIn('888 points',self.view('points',guild='22'))
    def test_profile(self): self.assertIn('private1',self.view('profile')); self.assertNotIn('private5',self.view('profile'))
    def test_leaderboard(self):
        output=self.view('leaderboard'); self.assertIn('beta: 20',output); self.assertIn('zero: 0',output)
        for secret in ('private','other','review','999','888'): self.assertNotIn(secret,output)
    def test_review(self): self.assertIn('not approved',self.view('points',member='104'))
    def test_unregistered(self): self.assertIn('Register',self.view('profile',member='999'))
    def test_suspended(self): self.assertIn('not connected',self.view('points',guild='33'))
    def test_dm(self): self.assertIn('inside',self.view('points',guild=None))
    def test_help(self): self.assertIn('/profile',self.view('help',member='999'))
    def test_readonly(self):
        for action in ('profile','points','rank','leaderboard','help'): self.view(action)
        self.assertFalse(self.db.new or self.db.dirty or self.db.deleted)
if __name__=='__main__': unittest.main()
