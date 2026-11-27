from pathlib import Path
import shutil
import py_compile

path = Path("backend/app/api/kick_webhooks.py")
backup = path.with_suffix(".py.before-command-fix")

original = path.read_text(encoding="utf-8")

start = original.find("    giveaway_response = enter_giveaway(")
end = original.find("\n    if giveaway_response:", start)

if start == -1 or end == -1:
    raise SystemExit("Expected giveaway block not found. No changes made.")

block = original[start:end]

commands = '''    command_word = message.split(maxsplit=1)[0].lower()
    slot_settings = get_slot_settings(db, streamer.id)
    known_commands = {
        "!ping", "!help", "!signup", "!points",
        "!rank", "!top", "!shop", "!buy", "!queue",
    }

    if slot_settings.slot_command_enabled:
        known_commands.add(slot_settings.slot_command.lower())

    giveaway_response = None
    if command_word not in known_commands:
'''

replacement = commands + "\n".join(
    "    " + line for line in block.split("\n")
    if line.strip()
)

updated = original[:start] + replacement + original[end:]

shutil.copy2(path, backup)
path.write_text(updated, encoding="utf-8")

try:
    py_compile.compile(str(path), doraise=True)
except Exception:
    shutil.copy2(backup, path)
    raise

print("SUCCESS: Chat commands now bypass giveaway processing.")
print("Backup:", backup)
