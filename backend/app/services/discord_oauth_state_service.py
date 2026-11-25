
import hashlib
import secrets

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from backend.app.models.discord_oauth_state import DiscordOAuthState


DISCORD_OAUTH_STATE_LIFETIME_MINUTES = 10


def hash_oauth_state(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def create_discord_oauth_state(
    db: Session,
    streamer_id: int,
) -> str:
    state = secrets.token_urlsafe(32)

    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=DISCORD_OAUTH_STATE_LIFETIME_MINUTES
    )

    oauth_state = DiscordOAuthState(
        streamer_id=streamer_id,
        state_hash=hash_oauth_state(state),
        expires_at=expires_at,
    )

    try:
        db.add(oauth_state)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return state


def consume_discord_oauth_state(
    db: Session,
    state: str,
) -> int | None:
    if not state:
        return None

    state_hash = hash_oauth_state(state)

    oauth_state = (
        db.query(DiscordOAuthState)
        .filter(
            DiscordOAuthState.state_hash == state_hash,
        )
        .with_for_update()
        .first()
    )

    if oauth_state is None:
        return None

    now = datetime.now(timezone.utc)

    if oauth_state.expires_at <= now:
        db.delete(oauth_state)
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise
        return None

    streamer_id = oauth_state.streamer_id
    db.delete(oauth_state)

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return streamer_id
