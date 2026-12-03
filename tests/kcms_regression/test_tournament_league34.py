import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from backend.app.services.tournament_league import league_round, standings

class LeagueTests(unittest.TestCase):
    def test_round_robin(self):
        for n in (2,3,4,16):
            r=league_round(list(range(1,n+1))); pairs=[(m['a'],m['b']) for m in r['matches']]; self.assertEqual(len(pairs),n*(n-1)//2); self.assertEqual(len(set(pairs)),len(pairs)); self.assertEqual(len({m['id'] for m in r['matches']}),len(pairs))
    def test_invalid(self):
        for ids in ([1],[1,1],list(range(17))):
            with self.assertRaises(ValueError): league_round(ids)
    def test_unique_leader_and_undo(self):
        r=league_round([1,2,3]); a,b,c=r['matches']; a['winner']=1;b['winner']=1;c['winner']=2
        rows=standings([1,2,3],[r]); self.assertEqual([(x['id'],x['rank'],x['wins']) for x in rows],[(1,1,2),(2,2,1),(3,3,0)])
        a['winner']=None; self.assertEqual([x['rank'] for x in standings([1,2,3],[r])],[1,1,3])
    def test_shared_rank(self):
        r=league_round([1,2,3]); a,b,c=r['matches']; a['winner']=1;b['winner']=3;c['winner']=2
        self.assertEqual([x['rank'] for x in standings([1,2,3],[r])],[1,1,1])
    def test_pending(self):
        r=league_round([1,2]); self.assertEqual([x['played'] for x in standings([1,2],[r])],[0,0])


class LeagueRouteTests(unittest.TestCase):
    def setUp(self):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        from backend.app.models.streamer import Streamer
        from backend.app.models.user import User
        from backend.app.models.tournament import Tournament
        from backend.app.models.tournament_participant import TournamentParticipant
        from backend.app.api import tournaments as api
        from types import SimpleNamespace
        self.api=api; self.engine=create_engine('sqlite://')
        for model in (Streamer,User,Tournament,TournamentParticipant): model.__table__.create(self.engine)
        self.db=Session(self.engine); self.db.add_all([Streamer(id=1,name='A',slug='a'),Streamer(id=2,name='B',slug='b')]); self.db.commit()
        self.account=SimpleNamespace(streamer_id=1,role='owner'); self.other=SimpleNamespace(streamer_id=2,role='owner')
    def tearDown(self): self.db.close(); self.engine.dispose()
    def create_match(self, fmt):
        api=self.api; result=api.create(api.NewTournament(title='Test',max_participants=3,format=fmt),self.account,self.db); tid=result['id']
        for i in range(3): api.add_player(tid,api.NewParticipant(kick_username=f'p{i}',slot='slot',bet='1.00' if i==0 else '2.00'),self.account,self.db)
        return tid,api.start(tid,self.account,self.db)
    def test_league_complete_and_undo(self):
        api=self.api; tid,data=self.create_match('league'); self.assertEqual(len(data['rounds'][0]['matches']),3)
        for m in data['rounds'][0]['matches']: data=api.result(tid,m['id'],api.BattleResult(payout_a='2',payout_b='1'),self.account,self.db)
        self.assertEqual(data['status'],'completed'); self.assertEqual(data['standings'][0]['wins'],2)
        data=api.undo_result(tid,'r1m1',self.account,self.db); self.assertEqual(data['status'],'active'); self.assertIsNone(data['champion_id']); self.assertEqual(len(data['rounds']),1)
    def test_knockout_unchanged(self):
        api=self.api; tid,data=self.create_match('knockout'); self.assertEqual(len(data['rounds'][0]['matches']),2)
        data=api.result(tid,'r1m1',api.BattleResult(payout_a='2',payout_b='3'),self.account,self.db)
        self.assertEqual(len(data['rounds']),2); self.assertEqual(data['rounds'][0]['matches'][0]['winner'],data['participants'][0]['id'])
    def test_tenant_isolation_and_duplicate(self):
        from fastapi import HTTPException
        api=self.api; tid,data=self.create_match('league')
        with self.assertRaises(HTTPException) as exc: api.result(tid,'r1m1',api.BattleResult(payout_a='2',payout_b='1'),self.other,self.db)
        self.assertEqual(exc.exception.status_code,404)
        api.result(tid,'r1m1',api.BattleResult(payout_a='2',payout_b='1'),self.account,self.db)
        with self.assertRaises(HTTPException) as exc: api.result(tid,'r1m1',api.BattleResult(payout_a='2',payout_b='1'),self.account,self.db)
        self.assertEqual(exc.exception.status_code,409)
