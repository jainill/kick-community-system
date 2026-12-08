"""Development-only restore into a new disposable local PostgreSQL database."""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import uuid
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.core.config import get_settings


def verify_archive(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink() or path.suffix != '.dump':
        raise ValueError('Select a trusted local .dump file.')
    checksum = path.with_suffix('.sha256')
    if not checksum.is_file() or checksum.is_symlink():
        raise ValueError('A matching SHA256 sidecar is required; create a new backup first.')
    with path.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != checksum.read_text(encoding='ascii').strip():
        raise ValueError('Backup checksum mismatch.')
    return path.resolve()


def restore_args(executable, settings, username, target, archive):
    if not target.startswith('kcms_restore_test_') or target == settings.DB_NAME:
        raise ValueError('Restore target must be a new isolated database.')
    return [str(executable), '--no-password', '--host', settings.DB_HOST, '--port', str(settings.DB_PORT),
            '--username', username, '--dbname', target, '--no-owner', '--no-privileges',
            '--exit-on-error', '--single-transaction', str(archive)]


def main():
    import psycopg
    from psycopg import sql
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, help='Trusted archive with SHA256 sidecar under backups/database; defaults to latest.')
    parser.add_argument('--admin-user', help='Optional local database administrator role; prompts privately for password.')
    args = parser.parse_args()
    settings = get_settings()
    if settings.APP_ENV != 'development' or settings.DB_HOST not in ('localhost','127.0.0.1','::1'):
        raise SystemExit('Restore verification is limited to local development PostgreSQL.')
    directory = (ROOT / 'backups' / 'database').resolve()
    candidates = sorted(directory.glob('*.dump'), key=lambda p: p.stat().st_mtime, reverse=True)
    archive = args.archive or next((p for p in candidates if p.with_suffix('.sha256').is_file()), None)
    if archive is None or archive.resolve().parent != directory:
        raise SystemExit('No trusted checksum-backed archive selected in backups/database.')
    archive = verify_archive(archive)
    executable = shutil.which('pg_restore')
    if not executable and os.name == 'nt':
        candidate = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'PostgreSQL' / '18' / 'bin' / 'pg_restore.exe'
        if candidate.is_file(): executable = str(candidate)
    if not executable: raise SystemExit('pg_restore not found.')
    username = args.admin_user or settings.DB_USER
    password = getpass('Local PostgreSQL administrator password: ') if args.admin_user else settings.DB_PASSWORD.get_secret_value()
    target = 'kcms_restore_test_' + uuid.uuid4().hex
    if target == settings.DB_NAME: raise RuntimeError('Refusing live database target.')
    options = dict(host=settings.DB_HOST, port=settings.DB_PORT, user=username, password=password, connect_timeout=10)
    env = os.environ.copy(); env['PGPASSWORD'] = password
    created = False
    try:
        with psycopg.connect(dbname='postgres', autocommit=True, **options) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {} TEMPLATE template0').format(sql.Identifier(target)))
            created = True
        subprocess.run(restore_args(executable, settings, username, target, archive), env=env, check=True)
        with psycopg.connect(dbname=target, **options) as conn:
            revisions = conn.execute('SELECT version_num FROM alembic_version').fetchall()
            tables = conn.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'").fetchone()[0]
            if not revisions or tables < 1: raise RuntimeError('Restored schema incomplete.')
            for table in ('streamers','users','platform_accounts','dashboard_accounts','platform_sessions'):
                conn.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()
            print('Restore verified: readable revision,', tables, 'public tables; core tables accessible.')
            print('Restored revision:', ', '.join(r[0] for r in revisions))
    finally:
        if created:
            try:
                with psycopg.connect(dbname='postgres', autocommit=True, **options) as admin:
                    admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(target)))
                print('Isolated restore database removed. Live database unchanged.')
            except Exception:
                print('Temporary database cleanup failed. Remove only this test database manually:', target, file=sys.stderr)
                raise

if __name__ == '__main__': main()
