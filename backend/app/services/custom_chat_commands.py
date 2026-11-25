"""Tenant-aware customizable Kick commands and optional timed announcements."""
import re
import time
from threading import Lock
from sqlalchemy.orm import Session
from backend.app.models.chat_command import ChatCommand
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount

RESERVED = {'!ping','!help','!signup','!points','!rank','!top','!shop','!buy','!queue'}
VARIABLES = {'username','points','command','args'}
NAME = re.compile(r'^![a-z0-9][a-z0-9_-]{0,39}$')
_last = {}
_lock = Lock()

def normalized_name(raw):
    name = (raw or '').strip().lower()
    if not name.startswith('!'):
        name = '!' + name
    if not NAME.fullmatch(name):
        raise ValueError('Command must be 1–40 characters: letters, digits, underscores or hyphens.')
    return name

def validate_command(db, streamer_id, name, aliases, exclude_id=None):
    from backend.app.services.slot_queue_service import get_slot_settings
    slot = get_slot_settings(db, streamer_id)
    blocked = RESERVED | {slot.slot_command.lower()}
    own = [normalized_name(name)] + [normalized_name(a) for a in aliases]
    if len(own) != len(set(own)):
        raise ValueError('Duplicate command name or alias.')
    if set(own) & blocked:
        raise ValueError('This command name is reserved for a built-in KCMS command.')
    existing = db.query(ChatCommand).filter(ChatCommand.streamer_id == streamer_id).all()
    for cmd in existing:
        if cmd.id == exclude_id:
            continue
        used = {cmd.name.lower()} | {a.lower() for a in (cmd.aliases or [])}
        if set(own) & used:
            raise ValueError('This name or alias is already used by another command.')
    return own[0], own[1:]

def _is_moderator(sender):
    # Kick webhook sender badges can take different shapes. Treat unknown as viewer.
    badges = sender.get('identity', {}).get('badges', []) if isinstance(sender.get('identity'), dict) else sender.get('badges', [])
    values = []
    for b in badges if isinstance(badges, list) else []:
        values.append(str(b.get('type','')).lower() if isinstance(b,dict) else str(b).lower())
    return any(v in {'moderator','mod','broadcaster'} for v in values)

def render_response(db, streamer_id, cmd, username, args):
    # Deliberately not eval, str.format or any executable templating.
    profile = db.query(User).filter(User.streamer_id == streamer_id, User.kick_username.ilike(username), User.status == 'approved').first()
    points = 0
    if profile:
        account = db.query(PointsAccount).filter(PointsAccount.streamer_id == streamer_id, PointsAccount.user_id == profile.id).first()
        if account: points = account.balance
    fields = {'username':username, 'points':str(points), 'command':cmd.name, 'args':args[:160]}
    return re.sub(r'\{(username|points|command|args)\}',lambda m:fields[m.group(1)],cmd.response or '')[:500]

def handle_custom_command(db: Session, streamer_id: int, message: str, sender: dict, broadcaster_id: str):
    parts = message.strip().split(maxsplit=1)
    if not parts or not parts[0].startswith('!'): return None
    trigger = parts[0].lower()
    cmds = db.query(ChatCommand).filter(ChatCommand.streamer_id == streamer_id, ChatCommand.enabled.is_(True)).all()
    cmd = next((c for c in cmds if trigger == c.name.lower() or trigger in [str(a).lower() for a in (c.aliases or [])]), None)
    if not cmd: return None
    sender_id = str(sender.get('user_id',''))
    owner = sender_id == str(broadcaster_id)
    if cmd.permission == 'broadcaster' and not owner: return None
    if cmd.permission == 'moderator' and not (owner or _is_moderator(sender)): return None
    now = time.monotonic()
    key=(streamer_id,cmd.id,sender_id or sender.get('username','').casefold())
    with _lock:
        if now - _last.get(key, float('-inf')) < cmd.cooldown_seconds: return None
        _last[key]=now
        if len(_last)>15000:
            for k in list(_last)[:5000]: _last.pop(k,None)
    return render_response(db,streamer_id,cmd,sender.get('username',''),parts[1] if len(parts)>1 else '')
