"""Identity-bound short-lived sessions, with optional disclosed first-party fraud indicators."""
import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from sqlalchemy import func, and_, or_, exists
from backend.app.models.community_registration import CommunityRegistrationSession, CommunityRegistrationEvent
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.schemas.user import UserRegistration
from backend.app.services.owner_security import cutoff
from ipaddress import ip_address
from cryptography.fernet import Fernet, InvalidToken

PREFIX = '/community-registration'
COOKIE = 'kcms_registration'
TTL = timedelta(minutes=30)

class RegistrationError(Exception):
    pass

class RegistrationAccessLogFilter(logging.Filter):
    """Redact registration/OAuth queries and legacy overlay path credentials."""
    def filter(self, record):
        args = record.args
        if not (isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str)):
            return True
        path = args[2].split('?', 1)[0]
        api_prefix = '/api' if path.startswith('/api/') else ''
        route = path[len(api_prefix):]
        callbacks = {
            '/kick/integration/callback', '/platform/kick-bot/callback',
            '/dashboard/onboarding/discord/callback',
        }
        replacement = None
        if route == PREFIX or route.startswith(PREFIX + '/') or route.rstrip('/') in callbacks:
            replacement = path
        for prefix in ('/bonus-hunts/overlay/', '/tournaments/overlay/'):
            if route.startswith(prefix):
                replacement = api_prefix + prefix + '[redacted]'
                break
        if replacement is not None:
            record.args = (*args[:2], replacement, *args[3:])
        return True

def now():
    return datetime.now(timezone.utc)

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def oauth_state(token):
    return digest('oauth-state:'+token)

def security_cipher(settings):
    if not settings.COMMUNITY_REGISTRATION_IP_ENABLED or not settings.COMMUNITY_REGISTRATION_IP_KEY:
        return None
    return Fernet(settings.COMMUNITY_REGISTRATION_IP_KEY.get_secret_value().encode())

def encrypt_ip(request,settings):
    cipher=security_cipher(settings)
    if cipher is None or not request.client: return None
    try:
        ip=ip_address(request.client.host)
        # Ignore private, loopback and reserved addresses; never trust caller-supplied headers.
        return cipher.encrypt(str(ip).encode()).decode() if ip.is_global else None
    except ValueError: return None

def reveal_registration_ip(value,settings):
    try:
        cipher=security_cipher(settings)
        return cipher.decrypt(value.encode()).decode() if value and cipher else None
    except (ValueError,TypeError,InvalidToken): return None

def purge_registration_records(db):
    E = CommunityRegistrationEvent
    removed = exists().where(and_(User.id == E.user_id, User.streamer_id == E.streamer_id, User.status == 'deleted'))
    # No age cutoff for active member-linked evidence. Keep anonymous recent security events only.
    sessions = db.query(CommunityRegistrationSession).filter(CommunityRegistrationSession.expires_at < now()).delete(synchronize_session=False)
    events = db.query(E).filter(or_(removed, and_(E.user_id.is_(None), E.created_at < cutoff()))).delete(synchronize_session=False)
    return {'sessions_removed': sessions, 'events_removed': events}


def cleanup(db):
    purge_registration_records(db)
    db.commit()

def public_prefix(settings):
    """Browser-facing path; the backend router stays unprefixed behind Nginx."""
    return ('/api' if getattr(settings, 'COMMUNITY_REGISTRATION_BEHIND_API_PROXY', False) else '') + PREFIX


def public_origin(settings):
    raw = (settings.COMMUNITY_REGISTRATION_ORIGIN or '').rstrip('/')
    p = urlsplit(raw)
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.path or p.query or p.fragment or any(c.isspace() for c in raw):
        raise RegistrationError('Registration requires a configured HTTPS origin.')
    if not settings.get_discord_bot_token() or (not getattr(settings, "COMMUNITY_REGISTRATION_BOT_CONFIRMATION", False) and (not settings.DISCORD_CLIENT_ID or not settings.DISCORD_CLIENT_SECRET)):
        raise RegistrationError('Discord registration authorization is not configured.')
    if settings.COMMUNITY_REGISTRATION_IP_ENABLED:
        try:
            if security_cipher(settings) is None: raise ValueError()
        except (ValueError,TypeError): raise RegistrationError('Registration security encryption is not configured.')
    return raw

def existing(db, streamer_id, discord_id):
    return db.query(User).filter_by(streamer_id=streamer_id, discord_id=discord_id).first()

def issue(db, guild_id, discord_id, settings):
    origin = public_origin(settings)
    row = db.query(Streamer).filter_by(discord_guild_id=str(guild_id), is_active=True).with_for_update().first()
    if row is None: raise RegistrationError('This community is not available.')
    if existing(db,row.id,str(discord_id)): raise RegistrationError('Your Discord account is already registered in this community.')
    t = now()
    db.query(CommunityRegistrationSession).filter(CommunityRegistrationSession.expires_at < t-timedelta(hours=1)).delete(synchronize_session=False)
    count = db.query(CommunityRegistrationSession).filter_by(streamer_id=row.id,discord_id=str(discord_id)).filter(CommunityRegistrationSession.created_at >= t-timedelta(minutes=15)).count()
    if count >= 5: raise RegistrationError('Too many registration attempts. Please try again in 15 minutes.')
    token = secrets.token_urlsafe(32)
    db.add(CommunityRegistrationSession(streamer_id=row.id,guild_id=str(guild_id),discord_id=str(discord_id),token_hash=digest(token),confirmation_hash=digest('confirm:'+token) if getattr(settings, 'COMMUNITY_REGISTRATION_BOT_CONFIRMATION', False) else None,stage='issued',created_at=t,expires_at=t+TTL))
    db.commit()
    return origin+public_prefix(settings)+'/start?ticket='+token

def reject_archived_ticket(db, row):
    if db.query(User.id).filter(User.streamer_id == row.streamer_id,
        User.archived_discord_id == row.discord_id, User.archived_at >= row.created_at).first():
        raise RegistrationError('Registration session is no longer valid. Start again in Discord.')


def session(db, token, stage):
    if not token or len(token)>128: raise RegistrationError('Registration session is missing or expired. Start again in Discord.')
    row=db.query(CommunityRegistrationSession).filter_by(token_hash=digest(token),stage=stage).filter(CommunityRegistrationSession.expires_at>now()).with_for_update().first()
    if row is None: raise RegistrationError('Registration session is missing or expired. Start again in Discord.')
    reject_archived_ticket(db, row)
    return row

def rotate(row,stage):
    token=secrets.token_urlsafe(32); row.token_hash=digest(token); row.stage=stage
    return token

def verify_identity(row, discord_id):
    if row.discord_id != discord_id: raise RegistrationError('Discord account mismatch. Start again using the correct account.')

def record_identity_mismatch(db,token):
    # Record a failed attempt against the originating tenant, not the unrelated account.
    row=session(db,token,'exchanging')
    row.stage='consumed'
    db.add(CommunityRegistrationEvent(streamer_id=row.streamer_id,event_type='identity_mismatch',created_at=now()))
    db.commit()

def finish(db,row,kick,rainbet,request,settings,network_result="disabled", *, browser_match=None, device_category=None, network_match=None, captured_ip=None, metadata=None):
    # Lock tenant to serialize duplicate username review across concurrent web registrations.
    streamer=db.query(Streamer).filter_by(id=row.streamer_id,discord_guild_id=row.guild_id,is_active=True).with_for_update().first()
    if streamer is None: raise RegistrationError('This community is not available.')
    reject_archived_ticket(db, row)
    if existing(db,row.streamer_id,row.discord_id):
        row.stage='consumed';clear_pending(row);db.commit();return 'already'
    data=UserRegistration(discord_id=row.discord_id,kick_username=kick,rainbet_username=rainbet)
    duplicate= db.query(User).filter(User.streamer_id==row.streamer_id, User.status != "deleted", (func.lower(User.kick_username)==data.kick_username.lower()) | (func.lower(User.rainbet_username)==data.rainbet_username.lower())).first()
    member=User(streamer_id=row.streamer_id,discord_id=row.discord_id,kick_username=data.kick_username,rainbet_username=data.rainbet_username,status='review' if duplicate else 'approved',role='viewer')
    db.add(member); db.flush()
    row.stage='consumed'
    # Security logging is explicit, independently enabled and not used for approval.
    ip=encrypt_ip(request,settings) if request is not None else captured_ip
    recorded_at = now()
    db.add(CommunityRegistrationEvent(streamer_id=row.streamer_id,user_id=member.id,event_type="duplicate_details" if duplicate else "registration_completed",encrypted_ip=ip,browser_match=browser_match,device_category=device_category,network_match=network_match,security_metadata=metadata,created_at=recorded_at))
    if network_result in ('clear','hosting','detected','uncertain','unavailable'):
        # Network checks remain anonymous, with no extra identity/IP stored.
        db.add(CommunityRegistrationEvent(streamer_id=row.streamer_id,event_type='vpn_check_'+network_result,created_at=recorded_at))
    status=member.status; clear_pending(row); db.commit(); return status


def clear_pending(row):
    for name in ('confirmation_hash','pending_kick','pending_rainbet','pending_ip','pending_network','pending_browser','pending_device','pending_network_match','pending_metadata'):
        setattr(row, name, None)


def pending_for_discord(db, ticket, guild_id, discord_id):
    # Ticket possession alone is insufficient; both trusted Discord IDs must match.
    if not ticket or len(ticket)>128:
        raise RegistrationError('Registration is missing or expired. Start again.')
    row=db.query(CommunityRegistrationSession).filter_by(
        confirmation_hash=digest('confirm:'+ticket),stage='pending',guild_id=str(guild_id),discord_id=str(discord_id)
    ).filter(CommunityRegistrationSession.expires_at>now()).with_for_update().first()
    if row is None:
        raise RegistrationError('No submitted registration found. Complete the web form first, or start again.')
    reject_archived_ticket(db,row)
    return row


def confirm_discord(db, ticket, guild_id, discord_id, settings):
    if not getattr(settings,'COMMUNITY_WEB_REGISTRATION_ENABLED',False) or not getattr(settings,'COMMUNITY_REGISTRATION_BOT_CONFIRMATION',False):
        raise RegistrationError('Web registration is not available.')
    row=pending_for_discord(db,ticket,guild_id,discord_id)
    return finish(db,row,row.pending_kick,row.pending_rainbet,None,settings,
        network_result=row.pending_network or 'disabled',browser_match=row.pending_browser,
        device_category=row.pending_device,network_match=row.pending_network_match,captured_ip=row.pending_ip,metadata=row.pending_metadata)
