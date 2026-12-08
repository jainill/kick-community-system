"""Local operator-only backup. No web endpoint, password argument or automatic deletion."""
import hashlib
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.app.core.config import get_settings


def prune_scheduled(directory, days, now=None):
    """Only remove old scheduled backups with a valid matching checksum; keep two newest."""
    import time
    if days < 7:
        raise ValueError('Retention must be at least 7 days.')
    now = time.time() if now is None else now
    candidates = sorted(directory.glob('kcms-scheduled-*.dump'), key=lambda p: p.name, reverse=True)
    for path in candidates[2:]:
        checksum = path.with_suffix('.sha256')
        if path.is_symlink() or checksum.is_symlink() or not checksum.is_file() or now - path.stat().st_mtime < days * 86400:
            continue
        with path.open('rb') as stream:
            actual = hashlib.file_digest(stream, 'sha256').hexdigest()
        if checksum.read_text(encoding='ascii').strip() == actual:
            path.unlink()
            checksum.unlink()


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--scheduled', action='store_true')
    parser.add_argument('--retention-days', type=int, default=0)
    args = parser.parse_args()
    if args.retention_days and (not args.scheduled or args.retention_days < 7):
        parser.error('Retention is opt-in for scheduled backups only, minimum 7 days.')
    settings = get_settings()
    pgdump = shutil.which('pg_dump')
    if not pgdump and os.name == 'nt':
        candidate = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'PostgreSQL' / '18' / 'bin' / 'pg_dump.exe'
        if candidate.is_file():
            pgdump = str(candidate)
    if not pgdump:
        raise SystemExit('pg_dump not found; configure PATH.')
    restore = Path(pgdump).with_name('pg_restore.exe' if os.name == 'nt' else 'pg_restore')
    if not restore.is_file():
        raise SystemExit('pg_restore not found.')
    directory = ROOT / 'backups' / 'database'
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f')
    prefix = 'kcms-scheduled' if args.scheduled else 'kcms-batch37'
    target = directory / f'{prefix}-{stamp}.dump'
    partial = target.with_suffix('.partial')
    env = os.environ.copy()
    env['PGPASSWORD'] = settings.DB_PASSWORD.get_secret_value()
    try:
        subprocess.run([pgdump, '--no-password', '-Fc', '-h', settings.DB_HOST, '-p', str(settings.DB_PORT), '-U', settings.DB_USER, '-d', settings.DB_NAME, '-f', str(partial)], env=env, check=True)
        if not partial.is_file() or not partial.stat().st_size:
            raise RuntimeError('Empty backup')
        subprocess.run([str(restore), '--list', str(partial)], stdout=subprocess.DEVNULL, check=True)
        partial.rename(target)
        with target.open('rb') as stream:
            checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
        target.with_suffix('.sha256').write_text(checksum + '\n', encoding='ascii')
        print('Verified readable backup:', target)
        print('SHA256:', checksum)
        if args.retention_days:
            prune_scheduled(directory, args.retention_days)
    finally:
        partial.unlink(missing_ok=True)

if __name__ == '__main__':
    main()
