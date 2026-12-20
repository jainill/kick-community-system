"""Opt-in private security digest; no IPs, identifiers or provider metadata in email."""
from datetime import datetime, timedelta, timezone
import logging
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.models.community_registration import CommunityRegistrationEvent
from backend.app.models.owner_alert_dispatch import OwnerAlertDispatch
from backend.app.services.owner_email import deliver


def dispatch_security_digest(db, settings, now=None, send=deliver):
    if not getattr(settings, 'OWNER_EMAIL_SECURITY_ALERTS', False):
        return False
    now = now or datetime.now(timezone.utc)
    start = now.replace(minute=0, second=0, microsecond=0)
    if db.get(OwnerAlertDispatch, start):
        return False
    since = now - timedelta(hours=1)
    failed = db.query(OwnerSecurityEvent).filter(OwnerSecurityEvent.scope=='platform',
        OwnerSecurityEvent.successful.is_(False), OwnerSecurityEvent.created_at>=since).count()
    counts = dict(db.query(CommunityRegistrationEvent.event_type, func.count()).filter(
        CommunityRegistrationEvent.created_at >= since,
        CommunityRegistrationEvent.event_type.in_(['identity_mismatch','vpn_check_unavailable'])
    ).group_by(CommunityRegistrationEvent.event_type).all())
    mismatches = counts.get('identity_mismatch', 0)
    unavailable = counts.get('vpn_check_unavailable', 0)
    if failed < 5 and not mismatches and unavailable < 3:
        return False
    db.query(OwnerAlertDispatch).filter(OwnerAlertDispatch.window_start<now-timedelta(days=30)).delete(synchronize_session=False)
    db.add(OwnerAlertDispatch(window_start=start,status='claimed'))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return False
    # Claim before external I/O. Never retry an uncertain send automatically.
    try:
        send(settings, 'StreamVolt security digest', f'Security events in the last hour: {failed} failed owner sign-ins, {mismatches} Discord identity mismatches, {unavailable} unavailable VPN checks. Review the private owner security center. These events are not proof of account abuse.')
        status='sent'
    except Exception:
        logging.getLogger(__name__).warning('Owner security digest delivery failed')
        status='failed'
    row=db.get(OwnerAlertDispatch,start)
    if row:
        row.status=status
        db.commit()
    return status=='sent'
