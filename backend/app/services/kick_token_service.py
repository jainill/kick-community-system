import asyncio
from datetime import datetime, timedelta, timezone

import aiohttp

from backend.app.core.config import get_settings
from backend.app.models.kick_connection import KickConnection
from backend.app.models.streamer import Streamer
from backend.app.services.token_encryption import (
    encrypt_token,
    decrypt_token,
)


KICK_TOKEN_URL = "https://id.kick.com/oauth/token"
_refresh_locks: dict[int, asyncio.Lock] = {}


def _get_refresh_lock(streamer_id: int) -> asyncio.Lock:
    if streamer_id not in _refresh_locks:
        _refresh_locks[streamer_id] = asyncio.Lock()
    return _refresh_locks[streamer_id]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def _refresh_kick_tokens(refresh_token: str) -> dict:
    settings = get_settings()

    if not settings.KICK_CLIENT_ID or not settings.KICK_CLIENT_SECRET:
        raise RuntimeError("Kick OAuth client credentials are not configured.")

    payload = {
        "grant_type": "refresh_token",
        "client_id": settings.KICK_CLIENT_ID,
        "client_secret": settings.KICK_CLIENT_SECRET.get_secret_value(),
        "refresh_token": refresh_token,
    }

    timeout = aiohttp.ClientTimeout(total=20)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.post(
                KICK_TOKEN_URL,
                data=payload,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded"
                },
            ) as response:
                if response.status != 200:
                    raise RuntimeError(
                        f"Kick token refresh failed with HTTP {response.status}. "
                        "The streamer may need to reconnect their Kick account."
                    )

                data = await response.json(content_type=None)

        except aiohttp.ClientError as exc:
            raise RuntimeError(
                "Could not communicate with Kick OAuth."
            ) from exc

    access_token = data.get("access_token")
    new_refresh_token = data.get("refresh_token")
    expires_in = data.get("expires_in")

    if not isinstance(access_token, str) or not access_token:
        raise RuntimeError("Kick returned an invalid refreshed access token.")

    if not isinstance(new_refresh_token, str) or not new_refresh_token:
        raise RuntimeError("Kick returned an invalid refreshed refresh token.")

    if (
        isinstance(expires_in, bool)
        or not isinstance(expires_in, (int, float))
        or expires_in <= 0
    ):
        raise RuntimeError("Kick returned an invalid token expiry.")

    scope = data.get("scope")

    return {
        "access_token": access_token,
        "refresh_token": new_refresh_token,
        "expires_at": datetime.now(timezone.utc)
        + timedelta(seconds=expires_in),
        "scopes": scope.split() if isinstance(scope, str) and scope else None,
    }


async def get_valid_kick_credentials(db, streamer_id: int) -> dict | None:
    """
    Return usable credentials for one active streamer.
    Refreshes expiring tokens and saves the rotated token pair.
    """

    async with _get_refresh_lock(streamer_id):
        streamer = (
            db.query(Streamer)
            .filter(Streamer.id == streamer_id)
            .first()
        )

        if streamer is None or not streamer.is_active:
            return None

        connection = (
            db.query(KickConnection)
            .filter(
                KickConnection.streamer_id == streamer_id,
                KickConnection.is_connected.is_(True),
            )
            .first()
        )

        if connection is None:
            return None

        if (
            not connection.access_token_encrypted
            or not connection.refresh_token_encrypted
        ):
            raise RuntimeError("Kick connection is missing encrypted tokens.")

        access_token = decrypt_token(connection.access_token_encrypted)
        refresh_token = decrypt_token(connection.refresh_token_encrypted)

        now = datetime.now(timezone.utc)
        expires_at = connection.token_expires_at

        needs_refresh = (
            expires_at is None
            or _as_utc(expires_at) <= now + timedelta(seconds=60)
        )

        if needs_refresh:
            refreshed = await _refresh_kick_tokens(refresh_token)

            connection.access_token_encrypted = encrypt_token(
                refreshed["access_token"]
            )
            connection.refresh_token_encrypted = encrypt_token(
                refreshed["refresh_token"]
            )
            connection.token_expires_at = refreshed["expires_at"]

            if refreshed["scopes"] is not None:
                connection.scopes = " ".join(refreshed["scopes"])

            try:
                db.commit()
                db.refresh(connection)
            except Exception:
                db.rollback()
                raise

            access_token = refreshed["access_token"]

        scopes = connection.scopes.split() if connection.scopes else []

        if "chat:write" not in scopes:
            raise RuntimeError(
                "This Kick connection does not have the chat:write scope. "
                "Reconnect the streamer account with the required permission."
            )

        return {
            "streamer_id": streamer.id,
            "kick_user_id": connection.kick_user_id,
            "kick_username": connection.kick_username,
            "access_token": access_token,
            "scopes": scopes,
            "token_expires_at": connection.token_expires_at,
        }
