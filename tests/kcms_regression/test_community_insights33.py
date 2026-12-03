import csv, io, sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.audit_log import AuditLog
from backend.app.services.platform_community_export import export_registered_members, csv_safe
from types import SimpleNamespace

class CommunityCorrectionTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://')
        for model in (Streamer,User,PlatformAccount,AuditLog): model.__table__.create(self.engine)
        self.db=Session(self.engine)
        self.db.add_all([Streamer(id=1,name='A',slug='a'),Streamer(id=2,name='B',slug='b'),PlatformAccount(id=1,username='platform',password_hash='test',is_active=True)])
        self.db.add_all([User(id=1,streamer_id=1,discord_id='1',kick_username='=evil',rainbet_username='private',status='approved'),User(id=2,streamer_id=2,discord_id='2',kick_username='other',rainbet_username='private',status='approved')]); self.db.commit()
    def tearDown(self): self.db.close(); self.engine.dispose()
    def test_export_tenant_minimized(self):
        value=export_registered_members(self.db,1,self.db.get(PlatformAccount,1)); self.db.commit()
        rows=list(csv.reader(io.StringIO(value.lstrip('\ufeff')))); self.assertEqual(len(rows),2); self.assertEqual(rows[1][0],"'=evil"); self.assertNotIn('private',value); self.assertNotIn('other',value); self.assertEqual(self.db.query(AuditLog).one().actor_platform_account_id,1)
    def test_streamer_denied(self):
        with self.assertRaises(PermissionError): export_registered_members(self.db,1,SimpleNamespace(role='owner',is_active=True))
    def test_inactive_denied(self):
        account=self.db.get(PlatformAccount,1); account.is_active=False
        with self.assertRaises(PermissionError): export_registered_members(self.db,1,account)
    def test_formula_protection(self):
        for v in ('=1',' +1','-1','@SUM(1)','\ttext','\rtext'): self.assertTrue(csv_safe(v).startswith("'"))
    def test_removed_routes(self):
        root=Path(__file__).resolve().parents[2]; users=(root/'backend/app/api/users.py').read_text(); app=(root/'dashboard/src/App.tsx').read_text()
        for path in ('/insights/summary','/{user_id}/activity','/{user_id}/review','/export/csv'): self.assertNotIn(path,users)
        self.assertNotIn('CommunityInsights',app)
    def test_platform_route(self):
        src=(Path(__file__).resolve().parents[2]/'backend/app/api/platform_streamers.py').read_text(); section=src.split('def export_registered_community',1)[1]; self.assertIn('Depends(get_current_platform_account)',section); self.assertIn('no-store',section)
