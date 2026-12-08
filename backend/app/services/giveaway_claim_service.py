"""Backend-authoritative giveaway winner claims and streamer-confirmed payouts.

Claim deadlines are persisted in system_settings and locked on update. A Kick
message can only confirm a pending claim of its matching winner; it cannot
confirm or create a payout.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy.orm import Session
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.system_setting import SystemSetting
from backend.app.models.user import User
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.models.streamer import Streamer
from backend.app.services.audit_service import record_audit_log


def render_payout_template(template, fields, default):
    if not template: return default
    import re
    return re.sub(r"\{(winner|kick_username|amount|unit|giveaway_id)\}", lambda m: str(fields[m.group(1)]), template)[:1800]


def utcnow():
    return datetime.now(timezone.utc)


def claim_key(draw_id, user_id):
    return f"{draw_id}:{user_id}"


def get_claim(db, streamer_id, draw_id, user_id, lock=False):
    q = db.query(SystemSetting).filter(SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == 'giveaway_claim',
        SystemSetting.key == claim_key(draw_id, user_id))
    if lock: q = q.with_for_update().populate_existing()
    return q.first()


def create_draw_claims(db: Session, streamer_id: int, draw_id: int, *, commit=True):
    draw = db.query(GiveawayDraw).filter(GiveawayDraw.id == draw_id,
        GiveawayDraw.streamer_id == streamer_id).first()
    if draw is None: raise ValueError('Draw not found.')
    deadline = (utcnow() + timedelta(seconds=30)).isoformat()
    for winner in (draw.winners or []):
        uid = int(winner['user_id'])
        if get_claim(db, streamer_id, draw_id, uid) is not None: continue
        db.add(SystemSetting(streamer_id=streamer_id, category='giveaway_claim',
            key=claim_key(draw_id, uid), value={
                'draw_id': draw_id, 'giveaway_id': draw.giveaway_id,
                'user_id': uid, 'kick_username': winner['kick_username'],
                'rainbet_username': winner.get('rainbet_username'),
                'status': 'awaiting', 'deadline': deadline,
                'confirmed_at': None, 'payout': None, 'notification': None,
            }))
    if commit:
        db.commit()
    else:
        db.flush()


def claim_view(setting):
    item = dict(setting.value or {})
    if item.get('status') == 'awaiting' and item.get('deadline'):
        if utcnow() >= datetime.fromisoformat(item['deadline']):
            item['status'] = 'expired'
    return item


def list_claims(db, streamer_id):
    rows = db.query(SystemSetting).filter(SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == 'giveaway_claim',
        SystemSetting.value['status'].as_string() != 'dismissed').order_by(SystemSetting.id.desc()).limit(100).all()
    result = [claim_view(x) for x in rows]
    keys = [f"giveaway-payout:{x['draw_id']}:{x['user_id']}" for x in result if x.get('payout')]
    if keys:
        deliveries = db.query(NotificationDelivery).filter(
            NotificationDelivery.streamer_id == streamer_id,
            NotificationDelivery.idempotency_key.in_(keys)).all()
        by_key = {d.idempotency_key: d for d in deliveries}
        for item in result:
            delivery = by_key.get(f"giveaway-payout:{item['draw_id']}:{item['user_id']}")
            if delivery:
                item['notification'] = delivery.status
                item['notification_error'] = delivery.last_error if delivery.status == 'failed' else None
    return result


def confirm_from_chat(db, streamer_id: int, sender_id, username: str):
    """Return True when a winner claims by sending any message in the 30s window."""
    rows = db.query(SystemSetting).filter(SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == 'giveaway_claim').order_by(SystemSetting.id.desc()).limit(100).all()
    for item in rows:
        v = item.value or {}
        if v.get('status') != 'awaiting' or not v.get('deadline'): continue
        if utcnow() >= datetime.fromisoformat(v['deadline']): continue
        if str(v.get('kick_username', '')).casefold() != username.casefold(): continue
        winner = db.query(User).filter(User.id == v['user_id'],
            User.streamer_id == streamer_id, User.status == 'approved').first()
        if winner is None: continue
        # An associated Kick numeric identity takes precedence when available.
        if winner.kick_user_id and str(winner.kick_user_id) != str(sender_id): continue
        locked = get_claim(db, streamer_id, v['draw_id'], v['user_id'], lock=True)
        if locked is None: continue
        state = dict(locked.value or {})
        if state.get('status') != 'awaiting' or utcnow() >= datetime.fromisoformat(state['deadline']):
            continue
        state['status'] = 'confirmed'
        state['confirmed_at'] = utcnow().isoformat()
        locked.value = state
        db.commit()
        return True
    return False


def save_payout(db: Session, streamer_id: int, draw_id: int, user_id: int,
                amount: Decimal, unit: str, actor_role: str):
    claim = get_claim(db, streamer_id, draw_id, user_id, lock=True)
    if claim is None: raise ValueError('Winner claim not found.')
    item = dict(claim.value or {})
    if item.get('status') == 'awaiting' and utcnow() >= datetime.fromisoformat(item['deadline']):
        item['status'] = 'expired'
    if item.get('status') != 'confirmed':
        raise ValueError('Winner must confirm in Kick chat within 30 seconds before a payout is recorded.')
    if item.get('payout') is not None:
        raise ValueError('Payout already confirmed. Duplicate payout prevented.')
    draw = db.query(GiveawayDraw).filter(GiveawayDraw.id == draw_id,
        GiveawayDraw.streamer_id == streamer_id).first()
    if draw is None: raise ValueError('Draw is no longer available.')
    amount_text = format(amount, 'f')
    item['payout'] = {'amount': amount_text, 'unit': unit, 'confirmed_at': utcnow().isoformat(),
                      'confirmed_by_role': actor_role, 'status': 'streamer_confirmed'}
    # Delivery queue uses an explicitly configured notification channel; no silent fallback.
    config = db.query(DiscordNotification).filter(
        DiscordNotification.streamer_id == streamer_id,
        DiscordNotification.event_type.in_(['giveaway_winner', 'giveaway_payout']),
        DiscordNotification.enabled.is_(True)).order_by(DiscordNotification.id.desc()).first()
    streamer = db.query(Streamer).filter(Streamer.id == streamer_id).first()
    notification_status = 'not_configured'
    if config and streamer and streamer.discord_guild_id == config.guild_id:
        text = (f"Giveaway winner: {item['kick_username']} | "
                f"Prize: {amount_text} {unit} | Giveaway #{item['giveaway_id']} "
                f"(streamer-confirmed payout)")
        template = (config.options or {}).get('payout_template', '')
        fields = {'winner':str(item['kick_username']), 'kick_username':str(item['kick_username']),
                  'amount':amount_text, 'unit':unit, 'giveaway_id':str(item['giveaway_id'])}
        text = render_payout_template(template, fields, text)
        db.add(NotificationDelivery(streamer_id=streamer_id,
            notification_id=config.id, event_type='giveaway_payout',
            idempotency_key=f'giveaway-payout:{draw_id}:{user_id}',
            destination_guild_id=config.guild_id,
            destination_channel_id=config.channel_id,
            message_content=text, status='pending', attempts=0, max_attempts=3,
            payload={'giveaway_id': item['giveaway_id'], 'draw_id': draw_id,
                     'winner_user_id': user_id, 'amount': amount_text, 'unit': unit}))
        notification_status = 'queued'
    item['notification'] = notification_status
    item['status'] = 'paid_recorded'
    claim.value = item
    record_audit_log(db, streamer_id=streamer_id, action='giveaway_payout_confirmed',
        actor_role=actor_role, target_type='giveaway_draw', target_id=draw_id,
        after_data={'user_id': user_id, 'amount': amount_text, 'unit': unit,
                    'notification': notification_status}, source='dashboard')
    db.commit()
    return claim_view(claim)


def override_expired_claim(db: Session, streamer_id: int, draw_id: int,
                           user_id: int, actor_role: str, reason: str):
    claim = get_claim(db, streamer_id, draw_id, user_id, lock=True)
    if claim is None: raise ValueError('Winner claim not found.')
    item = dict(claim.value or {})
    if item.get('status') != 'awaiting' or utcnow() < datetime.fromisoformat(item['deadline']):
        raise ValueError('Only expired, unclaimed winners can be manually approved.')
    item['status'] = 'confirmed'
    item['confirmed_at'] = utcnow().isoformat()
    item['manual_override'] = {'reason': reason, 'actor_role': actor_role}
    claim.value = item
    record_audit_log(db, streamer_id=streamer_id,
        action='giveaway_expired_winner_manual_override', actor_role=actor_role,
        target_type='giveaway_draw', target_id=draw_id,
        after_data={'user_id': user_id, 'reason': reason}, source='dashboard')
    db.commit()
    return claim_view(claim)


def list_prize_history(db, streamer_id, offset=0, limit=50):
    """One confirmed prize per draw/member; delivery state is not payout state."""
    query = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == 'giveaway_claim',
        SystemSetting.value['payout']['status'].as_string() == 'streamer_confirmed')
    total = query.count()
    rows = query.order_by(SystemSetting.value['payout']['confirmed_at'].as_string().desc(),SystemSetting.id.desc()).offset(offset).limit(limit).all()
    result = [claim_view(row) for row in rows]
    draw_ids = {r['draw_id'] for r in result}
    draws = {d.id: d for d in db.query(GiveawayDraw).filter(
        GiveawayDraw.streamer_id == streamer_id, GiveawayDraw.id.in_(draw_ids)).all()} if draw_ids else {}
    keys = [f"giveaway-payout:{r['draw_id']}:{r['user_id']}" for r in result]
    deliveries = {d.idempotency_key: d for d in db.query(NotificationDelivery).filter(
        NotificationDelivery.streamer_id == streamer_id,
        NotificationDelivery.idempotency_key.in_(keys)).all()} if keys else {}
    output = []
    for item in result:
        draw = draws.get(item['draw_id'])
        delivery = deliveries.get(f"giveaway-payout:{item['draw_id']}:{item['user_id']}")
        payout = item['payout']
        output.append({'draw_id': item['draw_id'], 'user_id': item['user_id'],
            'giveaway_id': item['giveaway_id'], 'kick_username': item['kick_username'],
            'rainbet_username': item.get('rainbet_username'), 'amount': payout['amount'],
            'unit': payout['unit'], 'confirmed_at': payout.get('confirmed_at'),
            'draw_method': draw.draw_method if draw else None,
            'notification': delivery.status if delivery else item.get('notification') or 'unknown'})
    return {'total': total, 'records': output}


def dismiss_expired_claim(db: Session, streamer_id: int, draw_id: int, user_id: int, actor_role: str):
    """Persist an expired-claim rejection without deleting draw or payout evidence."""
    claim = get_claim(db, streamer_id, draw_id, user_id, lock=True)
    if claim is None:
        raise ValueError('Winner claim not found.')
    item = dict(claim.value or {})
    if item.get('status') == 'dismissed' and not item.get('payout'):
        return claim_view(claim)
    if item.get('payout') or item.get('status') not in ('awaiting', 'expired') or not item.get('deadline') or utcnow() < datetime.fromisoformat(item['deadline']):
        raise ValueError('Only expired, unpaid and unclaimed winners can be dismissed.')
    item['status'] = 'dismissed'
    item['dismissed_at'] = utcnow().isoformat()
    item['dismissed_by_role'] = actor_role
    claim.value = item
    record_audit_log(db, streamer_id=streamer_id, action='giveaway_expired_claim_dismissed',
        actor_role=actor_role, target_type='giveaway_draw', target_id=draw_id,
        after_data={'user_id': user_id}, source='dashboard')
    db.commit()
    return claim_view(claim)
