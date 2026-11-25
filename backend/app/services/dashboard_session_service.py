
import hashlib
import hmac
import secrets

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.models.dashboard_session import DashboardSession


def hash_session_token(token: str) -> str:
    settings = get_settings()

    if not settings.DASHBOARD_SESSION_SECRET:
        raise RuntimeError("DASHBOARD_SESSION_SECRET is not configured.")

    secret = settings.DASHBOARD_SESSION_SECRET.get_secret_value()

    return hmac.new(
        secret.encode("utf-8"),
        token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def create_dashboard_session(
    db: Session,
    dashboard_account_id: int,
    streamer_id: int,
) -> tuple[str, DashboardSession]:
    settings = get_settings()

    if not settings.DASHBOARD_SESSION_SECRET:
        raise RuntimeError("DASHBOARD_SESSION_SECRET is not configured.")

    if settings.DASHBOARD_SESSION_MAX_AGE <= 0:
        raise RuntimeError("DASHBOARD_SESSION_MAX_AGE must be positive.")

    session_token = secrets.token_urlsafe(48)

    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=settings.DASHBOARD_SESSION_MAX_AGE
    )

    session = DashboardSession(
        dashboard_account_id=dashboard_account_id,
        streamer_id=streamer_id,
        session_token_hash=hash_session_token(session_token),
        expires_at=expires_at,
    )

    try:
        db.add(session)
        db.commit()
        db.refresh(session)
    except Exception:
        db.rollback()
        raise

    return session_token, session


def validate_dashboard_session(
    db: Session,
    session_token: str,
) -> DashboardSession | None:
    if not session_token:
        return None

    token_hash = hash_session_token(session_token)

    return (
        db.query(DashboardSession)
        .filter(
            DashboardSession.session_token_hash == token_hash,
            DashboardSession.revoked_at.is_(None),
            DashboardSession.expires_at > datetime.now(timezone.utc),
        )
        .first()
    )


def revoke_dashboard_session(
    db: Session,
    session_token: str,
) -> bool:
    if not session_token:
        return False

    token_hash = hash_session_token(session_token)

    session = (
        db.query(DashboardSession)
        .filter(
            DashboardSession.session_token_hash == token_hash,
            DashboardSession.revoked_at.is_(None),
        )
        .first()
    )

    if session is None:
        return False

    session.revoked_at = datetime.now(timezone.utc)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return True
