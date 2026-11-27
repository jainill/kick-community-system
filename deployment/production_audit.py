"""Read-only checks for KCMS production blockers. Never prints secrets."""
from pathlib import Path
import re, sys
root = Path(__file__).resolve().parents[1]
checks = [
    ("backend/app/main.py", ["localhost:5173", "127.0.0.1:5173", "on_event"]),
    ("backend/app/api/kick_integration.py", ["localhost:5173", "localhost:8000", "127.0.0.1"]),
    ("backend/app/api/platform_kick_bot.py", ["localhost:5173", "localhost:8000", "127.0.0.1"]),
    ("backend/app/api/onboarding.py", ["localhost:5173", "localhost:8000", "127.0.0.1"]),
    ("dashboard/src/services/api.ts", ["localhost:8000"]),
    ("backend/app/core/config.py", ["get_env_file"]),
]
print("KCMS production readiness: read-only scan")
total=0
for name, patterns in checks:
    p=root/name
    if not p.exists(): continue
    data=p.read_text(encoding="utf-8-sig",errors="replace")
    for pattern in patterns:
        count=data.count(pattern)
        if count:
            print(f"REVIEW {name}: {pattern!r} (occurrences: {count})")
            total += 1
p=root/"backend/requirements.txt"
if p.exists():
    data=p.read_bytes()
    if data.startswith((b"\xff\xfe",b"\xfe\xff")):
        print("REVIEW backend/requirements.txt: UTF-16 encoding; Docker build includes temporary conversion")
        total+=1
print(f"Checks needing review: {total}")
print("No deployment or credential changes were made.")
