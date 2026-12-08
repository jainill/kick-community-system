
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.models.platform_session import PlatformSession


def hash_platform_session_token(token: str) -> str:
    settings = get_settings()

    if not settings.PLATFORM_SESSION_SECRET:
        raise RuntimeError(
            "PLATFORM_SESSION_SECRET is required for Platform Owner sessions."
        )

    secret = settings.PLATFORM_SESSION_SECRET.get_secret_value()

    return hmac.new(
        secret.encode(),
        b"kcms-owner-password-v2\0" + token.encode(),
        hashlib.sha256,
    ).hexdigest()


def create_platform_session(
    db: Session,
    platform_account_id: int,
):
    settings = get_settings()

    if not settings.PLATFORM_SESSION_SECRET:
        raise RuntimeError(
            "PLATFORM_SESSION_SECRET is required for Platform Owner sessions."
        )

    if settings.PLATFORM_SESSION_MAX_AGE <= 0:
        raise RuntimeError(
            "PLATFORM_SESSION_MAX_AGE must be greater than zero."
        )

    token = secrets.token_urlsafe(48)

    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=settings.PLATFORM_SESSION_MAX_AGE
    )

    session = PlatformSession(
        platform_account_id=platform_account_id,
        session_token_hash=hash_platform_session_token(token),
        expires_at=expires_at,
    )

    try:
        db.add(session)
        db.commit()
        db.refresh(session)
    except Exception:
        db.rollback()
        raise

    return token, session


def validate_platform_session(
    db: Session,
    session_token: str,
):
    if not session_token:
        return None

    token_hash = hash_platform_session_token(session_token)

    return (
        db.query(PlatformSession)
        .filter(
            PlatformSession.session_token_hash == token_hash,
            PlatformSession.revoked_at.is_(None),
            PlatformSession.expires_at > datetime.now(timezone.utc),
        )
        .first()
    )


def revoke_platform_session(
    db: Session,
    session_token: str,
) -> bool:
    if not session_token:
        return False

    token_hash = hash_platform_session_token(session_token)

    session = (
        db.query(PlatformSession)
        .filter(
            PlatformSession.session_token_hash == token_hash,
            PlatformSession.revoked_at.is_(None),
        )
        .first()
    )

    if not session:
        return False

    session.revoked_at = datetime.now(timezone.utc)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return True
