"""Isolated database tests; never load application settings or a real database."""
import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from sqlalchemy import create_engine, text
from backend.app.services.streamer_deletion import (
    REQUIRED, OPTIONAL, DeletionBlocked, preview_streamer_deletion, delete_streamer_data,
)


class DeletionTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.conn = self.engine.connect()
        self.conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        self.conn.exec_driver_sql("CREATE TABLE streamers (id INTEGER PRIMARY KEY, slug TEXT, is_active BOOLEAN)")
        self.conn.exec_driver_sql("CREATE TABLE platform_accounts (id INTEGER PRIMARY KEY)")
        self.conn.exec_driver_sql("INSERT INTO platform_accounts VALUES (99)")
        self.conn.exec_driver_sql("INSERT INTO streamers VALUES (1,'remove',0),(2,'keep',1)")
        # All supported paths populated; include dependencies with CASCADE, SET NULL,
        # NO ACTION, a self reference, and a non-FK security record.
        extras = {
            "giveaway_entries": ", parent_id INTEGER REFERENCES giveaways(id) ON DELETE CASCADE",
            "points_transactions": ", parent_id INTEGER REFERENCES users(id)",
            "dashboard_accounts": ", parent_id INTEGER REFERENCES dashboard_accounts(id) ON DELETE SET NULL",
            "audit_logs": ", parent_id INTEGER REFERENCES users(id) ON DELETE SET NULL",
            "owner_security_events": ", scope TEXT NOT NULL DEFAULT 'streamer'",
        }
        names = sorted((REQUIRED | OPTIONAL) - {"streamers"})
        for name in names:
            ref = "" if name == "owner_security_events" else " REFERENCES streamers(id)"
            self.conn.exec_driver_sql(f"CREATE TABLE {name} (id INTEGER PRIMARY KEY, streamer_id INTEGER{ref}{extras.get(name,'')})")
        for name in names:
            self.conn.exec_driver_sql(f"INSERT INTO {name} (id,streamer_id) VALUES(1,1),(2,2)")
        for name in ("giveaway_entries", "points_transactions", "audit_logs"):
            self.conn.exec_driver_sql(f"UPDATE {name} SET parent_id=id")
        self.conn.exec_driver_sql("INSERT INTO audit_logs (id,streamer_id) VALUES(3,NULL)")
        self.conn.exec_driver_sql("INSERT INTO owner_security_events (id,streamer_id,scope) VALUES(3,NULL,'platform')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.engine.dispose()

    def preview(self):
        return preview_streamer_deletion(self.conn, 1)

    def delete(self, slug="remove", counts=None):
        return delete_streamer_data(self.conn, 1, slug, self.preview()["counts"] if counts is None else counts)

    def test_every_tenant_table_removed_and_global_rows_preserved(self):
        preview = self.preview()
        self.assertEqual(preview["total"], len(REQUIRED | OPTIONAL))
        self.assertEqual(self.delete(), preview["counts"])
        self.conn.commit()
        for name in REQUIRED | OPTIONAL:
            col = "id" if name == "streamers" else "streamer_id"
            self.assertEqual(self.conn.execute(text(f"SELECT count(*) FROM {name} WHERE {col}=1")).scalar_one(), 0)
            self.assertEqual(self.conn.execute(text(f"SELECT count(*) FROM {name} WHERE {col}=2")).scalar_one(), 1)
        self.assertEqual(self.conn.execute(text("SELECT count(*) FROM platform_accounts")).scalar_one(), 1)
        for name in ("audit_logs", "owner_security_events"):
            self.assertEqual(self.conn.execute(text(f"SELECT count(*) FROM {name} WHERE streamer_id IS NULL")).scalar_one(), 1)

    def test_active_and_incorrect_confirmation(self):
        with self.assertRaises(DeletionBlocked):
            preview_streamer_deletion(self.conn, 2)
        with self.assertRaises(DeletionBlocked):
            self.delete("keep")
        self.assertEqual(self.preview()["total"], len(REQUIRED | OPTIONAL))

    def test_stale_preview_rejected(self):
        counts = self.preview()["counts"]
        self.conn.exec_driver_sql("INSERT INTO chat_commands VALUES(3,1)")
        with self.assertRaises(DeletionBlocked):
            self.delete(counts=counts)

    def test_cross_tenant_cascade_and_set_null_rejected(self):
        for name in ("giveaway_entries", "audit_logs", "dashboard_accounts"):
            with self.subTest(name=name):
                self.conn.exec_driver_sql(f"UPDATE {name} SET parent_id=1 WHERE id=2")
                with self.assertRaises(DeletionBlocked):
                    self.delete()
                self.conn.rollback()
                self.assertEqual(self.preview()["total"], len(REQUIRED | OPTIONAL))
                self.conn.rollback()

    def test_unknown_tenant_table_rejected(self):
        self.conn.exec_driver_sql("CREATE TABLE unknown_data (id INTEGER PRIMARY KEY, streamer_id INTEGER)")
        with self.assertRaises(DeletionBlocked):
            self.preview()

    def test_atomic_rollback(self):
        self.conn.exec_driver_sql("CREATE TRIGGER stop_delete BEFORE DELETE ON streamers BEGIN SELECT RAISE(ABORT,'test failure'); END;")
        self.conn.commit()
        with self.assertRaises(Exception):
            self.delete()
        self.conn.rollback()
        self.assertEqual(self.preview()["total"], len(REQUIRED | OPTIONAL))

    def test_required_tables_match_baseline_migrations(self):
        created = set()
        for file in (ROOT / "backend/alembic/versions").glob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8-sig"))
            for function in tree.body:
                if isinstance(function, ast.FunctionDef) and function.name == "upgrade":
                    for node in ast.walk(function):
                        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "create_table":
                            if node.args and isinstance(node.args[0], ast.Constant):
                                created.add(node.args[0].value)
        self.assertEqual(created - REQUIRED, {"platform_accounts", "platform_sessions", "platform_kick_bots", "platform_kick_bot_oauth_states", "owner_alert_dispatches"})
        self.assertTrue(REQUIRED <= created)


if __name__ == "__main__":
    unittest.main(verbosity=2)
