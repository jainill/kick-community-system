"""Opt-in reward ledger. No Discord changes, presence tracking or new tables."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from backend.app.models.points_account import PointsAccount
from backend.app.models.points_transaction import PointsTransaction
from backend.app.models.streamer import Streamer
from backend.app.models.system_setting import SystemSetting
from backend.app.models.user import User

MAX_BALANCE = 2_147_483_647

class EconomyRules(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    chat_enabled: bool = False
    chat_points: int = Field(default=0, ge=0, le=100000)
    chat_interval_seconds: int = Field(default=60, ge=1, le=86400)
    daily_enabled: bool = False
    daily_points: int = Field(default=0, ge=0, le=100000)
    reset_hour_utc: int = Field(default=0, ge=0, le=23)
    daily_cap: int = Field(default=0, ge=0, le=10000000)


def rules_row(db, tenant):
    return db.query(SystemSetting).filter_by(streamer_id=tenant, category='economy', key='rewards_v1').first()


def load_rules(db, tenant):
    row = rules_row(db, tenant)
    if row is None:
        return EconomyRules()
    try:
        value = row.value
        if isinstance(value, dict):
            value = {k: v for k, v in value.items() if k not in ('event_enabled', 'xp_per_point', 'xp_per_level')}
        return EconomyRules.model_validate(value)
    except ValidationError:
        # Corrupt configurations must never silently enable issuance.
        return EconomyRules()


def save_rules(db, tenant, rules):
    db.query(Streamer.id).filter(Streamer.id == tenant).with_for_update().one()
    row = rules_row(db, tenant)
    before = load_rules(db, tenant).model_dump()
    if row is None:
        row = SystemSetting(streamer_id=tenant, category='economy', key='rewards_v1')
        db.add(row)
    row.value = rules.model_dump()
    return before


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def day_start(now, hour):
    shifted = utc(now) - timedelta(hours=hour)
    return shifted.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=hour)


def eligible_member(db, tenant, sender):
    name = sender.get('username')
    sender_id = sender.get('user_id')
    if not isinstance(name, str) or not name.strip() or not sender_id:
        return None
    # Exact comparison, not ILIKE patterns. Never reward ambiguous registrations.
    users = db.query(User).filter(User.streamer_id == tenant, User.status == 'approved',
        func.lower(User.kick_username) == name.lower()).order_by(User.id).limit(2).with_for_update().all()
    if len(users) != 1:
        return None
    user = users[0]
    if user.kick_user_id and user.kick_user_id != str(sender_id):
        return None
    # A linked Kick ID belonging to a different profile must not be used.
    if db.query(User.id).filter(User.streamer_id == tenant, User.kick_user_id == str(sender_id), User.id != user.id).first():
        return None
    return user


def lock_account(db, tenant, user_id):
    # PostgreSQL unique constraint handles simultaneous first-time rewards.
    table = PointsAccount.__table__
    dialect = db.get_bind().dialect.name
    if dialect not in ('postgresql', 'sqlite'):
        raise RuntimeError('Unsupported reward database')
    insert = pg_insert if dialect == 'postgresql' else sqlite_insert
    db.execute(insert(table).values(streamer_id=tenant, user_id=user_id, balance=0,
        lifetime_earned=0, lifetime_spent=0).on_conflict_do_nothing(index_elements=['streamer_id', 'user_id']))
    return db.query(PointsAccount).filter_by(streamer_id=tenant, user_id=user_id).populate_existing().with_for_update().one()


def ledger(db, tenant, user_id):
    return db.query(PointsTransaction).filter_by(streamer_id=tenant, user_id=user_id)


def existing_key(db, tenant, key):
    return db.query(PointsTransaction).filter_by(streamer_id=tenant, idempotency_key=key).first()


def credit(db, account, amount, kind, key, rules, now, description):
    if amount <= 0 or account.balance + amount > MAX_BALANCE or account.lifetime_earned + amount > MAX_BALANCE:
        return False
    account.balance += amount
    account.lifetime_earned += amount
    db.add(PointsTransaction(streamer_id=account.streamer_id, user_id=account.user_id,
        amount=amount, transaction_type=kind, description=description,
        idempotency_key=key, created_at=now))
    db.flush()
    return True


def award_chat(db, tenant, sender, content, event_id, now=None, rules=None):
    if not isinstance(content, str) or not content.strip() or content.lstrip().startswith('!') or not event_id:
        return {}
    rules = rules if rules is not None else load_rules(db, tenant)
    if not ((rules.chat_enabled and rules.chat_points) or (rules.daily_enabled and rules.daily_points)):
        return {}
    user = eligible_member(db, tenant, sender)
    if user is None:
        return {}
    now = utc(now or datetime.now(timezone.utc))
    start = day_start(now, rules.reset_hour_utc)
    account = lock_account(db, tenant, user.id)
    # Recheck eligibility after acquiring the account lock.
    if not db.query(User.id).filter_by(id=user.id, streamer_id=tenant, status='approved').first():
        return {}
    if not db.query(Streamer.id).filter_by(id=tenant, is_active=True).first():
        return {}
    event = sha256(str(event_id).encode()).hexdigest()
    query = ledger(db, tenant, user.id)
    if any(existing_key(db, tenant, 'economy:'+kind+':'+event) for kind in ('chat','daily')):
        return {}
    used = int(query.filter(PointsTransaction.transaction_type.in_(('reward_chat','reward_daily')),
        PointsTransaction.created_at >= start).with_entities(func.coalesce(func.sum(PointsTransaction.amount),0)).scalar()) if rules.daily_cap else 0
    awards = {}
    # Daily reward is claimed on first eligible message, before participation reward.
    for kind, enabled, amount in (('daily', rules.daily_enabled, rules.daily_points), ('chat', rules.chat_enabled, rules.chat_points)):
        if not enabled or not amount or (rules.daily_cap and used + amount > rules.daily_cap):
            continue
        last = query.filter(PointsTransaction.transaction_type == 'reward_'+kind).with_entities(func.max(PointsTransaction.created_at)).scalar()
        if last is not None and (utc(last) >= start if kind == 'daily' else now - utc(last) < timedelta(seconds=rules.chat_interval_seconds)):
            continue
        if credit(db, account, amount, 'reward_'+kind, 'economy:'+kind+':'+event, rules, now, 'Daily participation reward' if kind == 'daily' else 'Chat participation reward'):
            awards[kind] = amount
            used += amount
    return awards
