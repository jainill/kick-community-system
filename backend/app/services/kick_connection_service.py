
from datetime import datetime

from sqlalchemy.orm import Session

from backend.app.models.kick_connection import KickConnection
from backend.app.services.token_encryption import (
    encrypt_token,
    decrypt_token,
)


def save_kick_connection(
    db: Session,
    streamer_id: int,
    kick_user_id: str,
    kick_username: str,
    access_token: str,
    refresh_token: str,
    token_expires_at: datetime | None = None,
    scopes: list[str] | None = None,
):
    """Create or update a streamer's encrypted Kick connection."""

    if not access_token or not refresh_token:
        raise ValueError("Both Kick OAuth tokens are required.")

    connection = (
        db.query(KickConnection)
        .filter(KickConnection.streamer_id == streamer_id)
        .first()
    )

    if connection is None:
        connection = KickConnection(streamer_id=streamer_id)
        db.add(connection)

    connection.kick_user_id = str(kick_user_id)
    connection.kick_username = kick_username
    connection.access_token_encrypted = encrypt_token(access_token)
    connection.refresh_token_encrypted = encrypt_token(refresh_token)
    connection.token_expires_at = token_expires_at
    connection.scopes = " ".join(scopes) if scopes else None
    connection.is_connected = True

    try:
        db.commit()
        db.refresh(connection)
    except Exception:
        db.rollback()
        raise

    return connection


def get_kick_connection(db: Session, streamer_id: int):
    """Retrieve a streamer's Kick connection metadata."""

    return (
        db.query(KickConnection)
        .filter(
            KickConnection.streamer_id == streamer_id,
            KickConnection.is_connected.is_(True),
        )
        .first()
    )


def get_decrypted_kick_tokens(db: Session, streamer_id: int):
    """Retrieve and decrypt OAuth tokens for an active connection."""

    connection = get_kick_connection(db, streamer_id)

    if connection is None:
        return None

    if not connection.access_token_encrypted or not connection.refresh_token_encrypted:
        raise RuntimeError(
            "Kick connection is marked active but its tokens are missing."
        )

    return {
        "access_token": decrypt_token(
            connection.access_token_encrypted
        ),
        "refresh_token": decrypt_token(
            connection.refresh_token_encrypted
        ),
        "token_expires_at": connection.token_expires_at,
        "scopes": connection.scopes.split() if connection.scopes else [],
    }


def disconnect_kick_connection(db: Session, streamer_id: int):
    """Disable a Kick connection and clear its stored tokens."""

    connection = (
        db.query(KickConnection)
        .filter(KickConnection.streamer_id == streamer_id)
        .first()
    )

    if connection is None:
        return False

    connection.is_connected = False
    connection.access_token_encrypted = None
    connection.refresh_token_encrypted = None
    connection.token_expires_at = None
    connection.scopes = None

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return True
