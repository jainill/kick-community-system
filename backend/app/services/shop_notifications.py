"""Durable, tenant-scoped reward summaries and purchase announcements.

Collection rows and purchase notices are committed with their business transaction.
The Discord worker atomically replaces due collection rows with bounded messages.
No provider calls are made while awarding points or recording purchases.
"""
from collections import defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import re
from sqlalchemy import func
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.streamer import Streamer

POINTS = 'points_rewards'
PURCHASE = 'shop_purchase'
STAGE = 'points_reward_collect'
DEFAULTS = {POINTS: 'Points rewards:\n{rewards}', PURCHASE: '{kick_username} bought {item_name} for {points} points. Pending fulfillment (purchase #{purchase_id}).'}
VARIABLES = {POINTS: {'rewards'}, PURCHASE: {'kick_username', 'item_name', 'points', 'purchase_id'}}


def validate_template(kind, text):
    text = text.strip() or DEFAULTS[kind]
    fields = re.findall(r'\{([^{}]+)\}', text)
    remainder = re.sub(r'\{[^{}]+\}', '', text)
    if len(text) > 500 or set(fields) - VARIABLES[kind] or '{' in remainder or '}' in remainder:
        raise ValueError('Invalid notification template or variable (maximum 500 characters).')
    if kind == POINTS and fields.count('rewards') != 1:
        raise ValueError('Include {rewards} exactly once.')
    if kind == PURCHASE and not {'kick_username', 'item_name', 'points'}.issubset(fields):
        raise ValueError('Include {kick_username}, {item_name} and {points}.')
    return text


def render(template, values):
    return re.sub(r'\{([^{}]+)\}', lambda m: str(values.get(m.group(1), m.group(0))), template)


def config_for(db, tenant, kind, lock=False):
    q = db.query(DiscordNotification).filter_by(streamer_id=tenant, event_type=kind).order_by(DiscordNotification.id)
    return (q.populate_existing().with_for_update() if lock else q).first()


def usable_config(db, tenant, kind):
    cfg = config_for(db, tenant, kind, lock=True)
    if not cfg or not cfg.enabled or not cfg.channel_id or not cfg.guild_id:
        return None
    guild = db.query(Streamer.discord_guild_id).filter_by(id=tenant, is_active=True).scalar()
    return cfg if guild == cfg.guild_id else None


def delivery(cfg, kind, key, content, **kwargs):
    return NotificationDelivery(streamer_id=cfg.streamer_id, notification_id=cfg.id,
        event_type=kind, idempotency_key=key, destination_guild_id=cfg.guild_id,
        destination_channel_id=cfg.channel_id, message_content=content,
        attempts=0, max_attempts=3, **kwargs)


def window_end(now, seconds):
    seconds = max(1, int(seconds))
    return datetime.fromtimestamp((int(now.timestamp()) // seconds + 1) * seconds, timezone.utc)


def stage_reward_notice(db, tenant, username, event_id, awards, seconds, now=None):
    cfg = usable_config(db, tenant, POINTS)
    if not cfg or not awards:
        return 'not_configured_or_no_award'
    key = 'points_reward_collect:' + sha256(str(event_id).encode()).hexdigest()
    if db.query(NotificationDelivery.id).filter_by(streamer_id=tenant, idempotency_key=key).first():
        return 'already_staged'
    now = now or datetime.now(timezone.utc)
    db.add(delivery(cfg, STAGE, key, '', status='collecting',
        next_retry_at=window_end(now, seconds),
        payload={'username': username, 'awards': dict(awards)}))
    return 'staged'


def queue_purchase_notice(db, tenant, username, item_name, points, purchase_id):
    cfg = usable_config(db, tenant, PURCHASE)
    if not cfg:
        return
    key = f'shop_purchase:{purchase_id}'
    if db.query(NotificationDelivery.id).filter_by(streamer_id=tenant, idempotency_key=key).first():
        return
    try:
        template = validate_template(PURCHASE, cfg.message_template)
    except ValueError:
        template = DEFAULTS[PURCHASE]
    content = render(template, dict(kick_username=username, item_name=item_name, points=points, purchase_id=purchase_id))
    if len(content) > 1800:
        content = render(DEFAULTS[PURCHASE], dict(kick_username=username, item_name=item_name, points=points, purchase_id=purchase_id))
    db.add(delivery(cfg, PURCHASE, key, content, status='pending', payload={'purchase_id': purchase_id}))


def reward_messages(records, template):
    """Aggregate actual amounts by viewer and category, then split safely."""
    totals = defaultdict(int)
    for row in records:
        p = row.payload or {}
        username = str(p.get('username', ''))[:100].casefold()
        if not username:
            continue
        for kind, amount in (p.get('awards') or {}).items():
            if kind in ('chat', 'daily') and type(amount) is int and amount > 0:
                totals[kind, username] += amount
    groups = defaultdict(list)
    for (kind, name), amount in totals.items():
        groups[kind, amount].append(name)
    try:
        template = validate_template(POINTS, template)
    except ValueError:
        template = DEFAULTS[POINTS]
    budget = 1800 - len(template.replace('{rewards}', ''))
    lines = []
    for (kind, amount), names in sorted(groups.items()):
        prefix = ('Daily bonus: ' if kind == 'daily' else '') + f'{amount} points received by: '
        line = prefix
        for name in sorted(names, key=str.casefold):
            addition = (', ' if line != prefix else '') + name
            if len(line) + len(addition) > budget:
                lines.append(line)
                line = prefix + name
            else:
                line += addition
        if line != prefix:
            lines.append(line)
    chunks = []
    chunk = ''
    for line in lines:
        if chunk and len(chunk) + 1 + len(line) > budget:
            chunks.append(render(template, {'rewards': chunk}))
            chunk = ''
        chunk += ('\n' if chunk else '') + line
    if chunk:
        chunks.append(render(template, {'rewards': chunk}))
    return chunks


def batch_due_rewards(db, now=None):
    """One due tenant/window per call. Config lock serializes writers and batching."""
    now = now or datetime.now(timezone.utc)
    first = db.query(NotificationDelivery).filter_by(event_type=STAGE, status='collecting').filter(
        NotificationDelivery.next_retry_at <= now).order_by(NotificationDelivery.next_retry_at, NotificationDelivery.id).first()
    if first is None:
        return 0
    tenant, notification_id, due = first.streamer_id, first.notification_id, first.next_retry_at
    cfg = db.query(DiscordNotification).filter_by(id=notification_id, streamer_id=tenant, event_type=POINTS).populate_existing().with_for_update().first()
    records = db.query(NotificationDelivery).filter_by(streamer_id=tenant, notification_id=notification_id,
        event_type=STAGE, status='collecting', next_retry_at=due).order_by(NotificationDelivery.id).with_for_update().limit(500).all()
    if not records:
        return 0
    guild = db.query(Streamer.discord_guild_id).filter_by(id=tenant, is_active=True).scalar()
    valid = [r for r in records if cfg and cfg.enabled and guild and guild == cfg.guild_id == r.destination_guild_id and cfg.channel_id == r.destination_channel_id]
    if valid:
        for i, content in enumerate(reward_messages(valid, cfg.message_template)):
            db.add(delivery(cfg, POINTS, f'points_reward_batch:{valid[0].id}:{i}', content,
                status='pending', payload={'collected': len(valid)}))
    # Staging rows never get sent directly. Retain keys but discard member payload.
    valid_ids = {r.id for r in valid}
    for row in records:
        row.status = 'batched' if row.id in valid_ids else 'cancelled'
        row.payload = None
    db.flush()
    return len(records)


def current_destination(db, row):
    """Only new notice types honor changed/disabled notification settings here."""
    if row.event_type not in (POINTS, PURCHASE):
        return True
    cfg = db.query(DiscordNotification).filter_by(id=row.notification_id, streamer_id=row.streamer_id,
        event_type=row.event_type).first()
    return bool(cfg and cfg.enabled and cfg.guild_id == row.destination_guild_id and cfg.channel_id == row.destination_channel_id)
