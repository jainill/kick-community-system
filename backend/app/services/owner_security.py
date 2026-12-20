"""Private dashboard login records, with bounded retention and optional encrypted IP."""
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
import logging
from cryptography.fernet import Fernet, InvalidToken
from backend.app.core.config import get_settings
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.models.streamer import Streamer

RETENTION_DAYS = 30
logger = logging.getLogger(__name__)


def cutoff():
    return datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)


def ip_cipher(settings):
    if not settings.OWNER_LOGIN_IP_ENABLED or not settings.OWNER_LOGIN_IP_KEY:
        return None
    return Fernet(settings.OWNER_LOGIN_IP_KEY.get_secret_value().encode())


def connection_ip_status(settings):
    if not settings.OWNER_LOGIN_IP_ENABLED:
        return "disabled"
    if not settings.OWNER_LOGIN_IP_KEY:
        return "configuration_error"
    try:
        ip_cipher(settings)
    except (ValueError, TypeError):
        return "configuration_error"
    return "configured_unverified"


def encrypt_connection_ip(request, settings):
    # Only use the ASGI client address. Never read arbitrary forwarded headers.
    # Production reverse proxy must be verified before IP collection is enabled.
    try:
        cipher = ip_cipher(settings)
        if cipher is None or not request.client:
            return None
        address = ip_address(request.client.host)
        if getattr(settings, "APP_ENV", "development") == "production":
            # Reject loopback, private, reserved and multicast instead of recording a proxy address.
            if not address.is_global or address.is_multicast or address.is_reserved or address.is_unspecified:
                return None
        return cipher.encrypt(str(address).encode()).decode()
    except (ValueError, TypeError):
        return None


def reveal_ip(value, settings):
    try:
        cipher = ip_cipher(settings)
        return cipher.decrypt(value.encode()).decode() if cipher and value else None
    except (ValueError, TypeError, InvalidToken):
        return None


def record_login(db, request, scope, successful, streamer_id=None, account_id=None):
    try:
        # A login started before suspension must not recreate security data
        # after a permanent tenant deletion. Hold the parent key until commit.
        if scope == "streamer" and streamer_id is not None:
            if db.query(Streamer.id).filter(Streamer.id == streamer_id).with_for_update(
                read=True, key_share=True
            ).first() is None:
                db.rollback()
                return
        db.query(OwnerSecurityEvent).filter(OwnerSecurityEvent.created_at < cutoff()).delete(synchronize_session=False)
        db.add(OwnerSecurityEvent(scope=scope, successful=successful, streamer_id=streamer_id,
            account_id=account_id, encrypted_ip=encrypt_connection_ip(request, get_settings()),
            created_at=datetime.now(timezone.utc)))
        db.commit()
    except Exception:
        db.rollback()
        # Preserve existing authentication availability; no raw exceptions or IPs logged.
        logger.warning("Dashboard security event could not be recorded")
