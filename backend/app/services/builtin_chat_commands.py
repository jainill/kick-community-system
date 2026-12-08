"""Configuration and dispatch policy for built-in Kick commands.

Business handlers remain in the existing services. Existing defaults are implicit,
so installing this batch does not create or change tenant configurations.
"""
import re
import time
from collections import OrderedDict
from threading import Lock
from sqlalchemy import func
from backend.app.models.chat_command import ChatCommand
from backend.app.models.shop_item import ShopItem
from backend.app.models.slot_queue import StreamerChatSettings
from backend.app.models.streamer import Streamer
from backend.app.models.system_setting import SystemSetting
from backend.app.models.user import User
from backend.app.services.custom_chat_commands import normalized_name, _is_moderator

CATEGORY = 'builtin_chat_commands'
SPECS = {
    'signup': ('!signup', 'Community registration', (), ('response',)),
    'points': ('!points', 'Points balance', ('points',), ('response', 'points')),
    'rank': ('!rank', 'Member ranking', ('rank', 'points'), ('response', 'rank')),
    'top': ('!top', 'Leaderboard', ('leaderboard',), ('response', 'leaderboard')),
    'shop': ('!shop', 'Reward shop', ('items', 'shop_url'), ('response', 'items', 'shop_url')),
    'buy': ('!buy', 'Purchase reward', (), ('response',)),
    'slot': ('!sc', 'Slot request', (), ('response',)),
}
FIXED = {'!ping', '!help', '!queue'}
# Keep original fixed defaults reserved, even when renamed. The slot primary
# name has always been configurable separately and is not statically reserved.
RESERVED_DEFAULTS = FIXED | {v[0] for k, v in SPECS.items() if k != 'slot'}
COMMON_VARIABLES = ('username', 'command', 'args', 'response')
PERMISSIONS = {'viewer', 'registered', 'moderator', 'broadcaster'}
TOKEN = re.compile(r'\{([^{}]+)\}')
_last = OrderedDict()
_cooldown_lock = Lock()


def default_config(key):
    return {'name': SPECS[key][0], 'aliases': [], 'enabled': True,
            'permission': 'viewer', 'cooldown_seconds': 0, 'response': ''}


def read_slot_settings(db, streamer_id):
    return db.query(StreamerChatSettings).filter_by(streamer_id=streamer_id).first()


def slot_row_for_write(db, streamer_id):
    """Caller holds the namespace lock; never commit during validation."""
    row = db.query(StreamerChatSettings).filter_by(streamer_id=streamer_id).populate_existing().first()
    if row is None:
        row = StreamerChatSettings(streamer_id=streamer_id, slot_command='!sc',
                                   slot_command_enabled=True, cooldown_minutes=60)
        db.add(row)
        db.flush()
    return row


def lock_command_namespace(db, streamer_id):
    """Serialize all dashboard writers of a tenant's command namespace."""
    if db.query(Streamer.id).filter(Streamer.id == streamer_id).with_for_update().first() is None:
        raise ValueError('Streamer not found.')


def load_builtin_commands(db, streamer_id, slot_settings=None):
    rows = db.query(SystemSetting).filter_by(streamer_id=streamer_id, category=CATEGORY).all()
    stored = {r.key: r.value for r in rows if r.key in SPECS and isinstance(r.value, dict)}
    slot = slot_settings if slot_settings is not None else read_slot_settings(db, streamer_id)
    configs = {}
    for key in SPECS:
        config = default_config(key)
        value = stored.get(key, {})
        config.update({k: value[k] for k in config if k in value})
        if key == 'slot' and slot is not None:
            config['name'] = slot.slot_command
            config['enabled'] = slot.slot_command_enabled
        config['key'] = key
        config['configured'] = key in stored
        configs[key] = config
    return configs


def triggers(config):
    return {str(x).strip().casefold() for x in [config['name'], *config.get('aliases', [])] if x}


def resolve_builtin(configs, trigger):
    trigger = trigger.casefold()
    for key, config in configs.items():
        if trigger in triggers(config):
            # Before this feature, disabled unconfigured slot names could still
            # be used for a different legacy route. Preserve that behaviour.
            if key == 'slot' and not config['enabled'] and not config['configured']:
                continue
            return config
    return None


def occupied_triggers(db, streamer_id, *, exclude_builtin=None, exclude_custom=None, exclude_shop=None):
    occupied = set(RESERVED_DEFAULTS)
    if exclude_builtin and exclude_builtin != 'slot':
        occupied.discard(SPECS[exclude_builtin][0])
    for key, config in load_builtin_commands(db, streamer_id).items():
        if key != exclude_builtin:
            occupied.update(triggers(config))
    for cmd in db.query(ChatCommand).filter_by(streamer_id=streamer_id).all():
        if cmd.id != exclude_custom:
            occupied.update(triggers({'name': cmd.name, 'aliases': cmd.aliases or []}))
    # Reserve configured shop triggers even when the item is disabled, so
    # re-enabling it cannot unexpectedly change command routing.
    for item in db.query(ShopItem).filter_by(streamer_id=streamer_id).all():
        if item.id != exclude_shop and item.purchase_command:
            occupied.add(item.purchase_command.strip().casefold())
    return occupied


def check_new_triggers(requested, previous, occupied):
    collision = (set(requested) - set(previous)) & set(occupied)
    if collision:
        raise ValueError('Command name or alias already reserved or in use: ' + ', '.join(sorted(collision)))


def validate_builtin(db, streamer_id, key, data):
    if key not in SPECS:
        raise ValueError('Unknown built-in command.')
    name = normalized_name(data['name'])
    aliases = [normalized_name(alias) for alias in data['aliases']]
    own = [name, *aliases]
    if len(set(own)) != len(own):
        raise ValueError('Duplicate command name or alias.')
    if key == 'slot' and not re.fullmatch(r'![a-z0-9_]{1,29}', name):
        raise ValueError('Slot command must use letters, digits or underscores (maximum 29 after !).')
    previous = load_builtin_commands(db, streamer_id)[key]
    check_new_triggers(own, triggers(previous), occupied_triggers(db, streamer_id, exclude_builtin=key))
    if data['permission'] not in PERMISSIONS:
        raise ValueError('Invalid permission.')
    cooldown = data['cooldown_seconds']
    if type(cooldown) is not int or not 0 <= cooldown <= 3600:
        raise ValueError('Cooldown must be a whole number from 0 to 3600 seconds.')
    response = data['response'].strip()
    validate_template(key, response)
    return {'name': name, 'aliases': aliases, 'enabled': data['enabled'],
            'permission': data['permission'], 'cooldown_seconds': cooldown, 'response': response}


def validate_template(key, template):
    if not template:
        return
    fields = set(TOKEN.findall(template))
    allowed = set(COMMON_VARIABLES) | set(SPECS[key][2])
    if fields - allowed:
        raise ValueError('Unknown response variable: ' + ', '.join(sorted(fields - allowed)))
    if '{' in TOKEN.sub('', template) or '}' in TOKEN.sub('', template):
        raise ValueError('Unmatched braces in response template.')
    if not fields.intersection(SPECS[key][3]):
        required = ' or '.join('{' + x + '}' for x in SPECS[key][3])
        raise ValueError('Include ' + required + ' to preserve the actual command result.')
    if key == 'rank' and 'response' not in fields and 'points' not in fields:
        raise ValueError('Rank templates must include {rank} and {points}, or {response}.')


def validate_slot_trigger(db, streamer_id, name, current):
    if name.casefold() == current.casefold():
        return
    configs = load_builtin_commands(db, streamer_id)
    occupied = occupied_triggers(db, streamer_id, exclude_builtin='slot')
    occupied.update(str(a).casefold() for a in configs['slot']['aliases'])
    check_new_triggers([name], [current.casefold()], occupied)


def validate_shop_trigger(db, streamer_id, name, item=None):
    if name is None or not name.strip():
        return None
    name = name.strip().casefold()
    old = (item.purchase_command or '').strip().casefold() if item else ''
    if name == old:
        # Do not modify already stored legacy triggers during unrelated edits.
        return item.purchase_command
    if not name.startswith('!'):
        raise ValueError('Purchase command must begin with !.')
    name = normalized_name(name)
    check_new_triggers([name], [], occupied_triggers(db, streamer_id, exclude_shop=item.id if item else None))
    return name


def save_builtin(db, streamer_id, key, config):
    if key == 'slot':
        slot = slot_row_for_write(db, streamer_id)
        slot.slot_command = config['name']
        slot.slot_command_enabled = config['enabled']
        # Slot queue cooldown_minutes and Discord settings are deliberately untouched.
    value = {k: v for k, v in config.items() if key != 'slot' or k not in ('name', 'enabled')}
    row = db.query(SystemSetting).filter_by(streamer_id=streamer_id, category=CATEGORY, key=key).first()
    if row:
        row.value = value
    else:
        db.add(SystemSetting(streamer_id=streamer_id, category=CATEGORY, key=key, value=value))


def can_invoke_builtin(db, streamer_id, config, sender, broadcaster_id, now=None):
    if not config['enabled']:
        return False
    sender_id = str(sender.get('user_id') or '')
    owner = bool(sender_id) and sender_id == str(broadcaster_id)
    permission = config['permission']
    if permission == 'broadcaster' and not owner:
        return False
    if permission == 'moderator' and not (owner or _is_moderator(sender)):
        return False
    if permission == 'registered':
        username = str(sender.get('username') or '').strip().lower()
        if not username or db.query(User.id).filter(User.streamer_id == streamer_id,
                func.lower(User.kick_username) == username, User.status == 'approved').first() is None:
            return False
    if permission not in PERMISSIONS:
        return False
    seconds = config['cooldown_seconds']
    if not seconds:
        return True
    now = time.monotonic() if now is None else now
    key = (streamer_id, config['key'], sender_id or str(sender.get('username') or '').casefold())
    with _cooldown_lock:
        if now - _last.get(key, float('-inf')) < seconds:
            return False
        _last[key] = now
        _last.move_to_end(key)
        while len(_last) > 15000:
            _last.popitem(last=False)
    return True


def render_builtin_response(config, response, username, argument, fields):
    if not config or not config['response']:
        return response
    values = {'username': username, 'command': config['name'], 'args': argument[:160], 'response': response, **fields}
    template = config['response']
    # Failed/unregistered queries retain their original errors if a variable is
    # unavailable; never invent points or ranks. No executable interpolation.
    if not set(TOKEN.findall(template)).issubset(values):
        return response
    rendered = TOKEN.sub(lambda m: str(values[m.group(1)]), template).strip()
    if not rendered or len(rendered) > 500 or len(rendered.encode('utf-8')) > 2048:
        return response
    return rendered


def command_help(configs):
    words = ['!ping', '!help']
    for key, cfg in configs.items():
        if cfg['enabled'] or (key == 'slot' and not cfg['configured']):
            suffix = ' <item>' if key == 'buy' else ' <slot>' if key == 'slot' else ''
            words.append(cfg['name'] + suffix)
    words.append('!queue.')
    return 'Commands: ' + ', '.join(words)


def pack_builtin(config, role):
    key = config['key']
    return {**{k: v for k, v in config.items() if k != 'configured'},
            'description': SPECS[key][1], 'variables': [*COMMON_VARIABLES, *SPECS[key][2]],
            'default': default_config(key),
            'editable': role in {'owner', 'moderator'} and (key != 'slot' or role == 'owner')}
