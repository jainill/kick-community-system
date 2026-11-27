from pathlib import Path
import shutil

path = Path("backend/app/api/kick_webhooks.py")
backup = path.with_suffix(".py.before-diagnostics")

original = path.read_text(encoding="utf-8")
updated = original

changes = [
    (
        '    if event_type != "chat.message.sent":',
        '''    logger.warning("KCMS DEBUG webhook event=%s", event_type)
    if event_type != "chat.message.sent":'''
    ),
    (
        '        if streamer is None:\n            return {"success": True, "ignored": True}',
        '''        logger.warning(
            "KCMS DEBUG streamer matched=%s",
            streamer.slug if streamer else "NONE",
        )
        if streamer is None:
            return {"success": True, "ignored": True}'''
    ),
    (
        '    if str(sender.get("user_id")) == str(credentials["kick_user_id"]):',
        '''    logger.warning(
        "KCMS DEBUG chat sender=%s command=%s broadcaster=%s",
        username,
        message.split(maxsplit=1)[0].lower(),
        str(sender.get("user_id")) == str(credentials["kick_user_id"]),
    )

    if str(sender.get("user_id")) == str(credentials["kick_user_id"]):'''
    ),
    (
        '        if not allow_dev_slot_test:\n            return',
        '''        logger.warning(
            "KCMS DEBUG broadcaster testing allowed=%s",
            allow_dev_slot_test,
        )
        if not allow_dev_slot_test:
            return'''
    ),
]

for old, new in changes:
    if updated.count(old) != 1:
        raise SystemExit(
            f"Expected exactly one match for: {old[:65]!r}. No files changed."
        )
    updated = updated.replace(old, new, 1)

shutil.copy2(path, backup)
path.write_text(updated, encoding="utf-8")

import py_compile

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("SUCCESS: Kick webhook diagnostics enabled.")
print("Backup:", backup)
