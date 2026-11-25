"""Platform-owned Kick bot credentials; never mixed with streamer tokens."""
import asyncio
from datetime import datetime, timedelta, timezone

from backend.app.models.platform_kick_bot import PlatformKickBot
from backend.app.services.token_encryption import encrypt_token, decrypt_token
from backend.app.services.kick_token_service import _refresh_kick_tokens

_refresh_lock = asyncio.Lock()


def utc(value):
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


async def get_platform_bot_token(db):
    async with _refresh_lock:
        bot = db.query(PlatformKickBot).filter(PlatformKickBot.id == 1, PlatformKickBot.is_connected.is_(True)).first()
        if bot is None:
            raise ValueError("Platform Kick bot is not connected.")
        if not bot.access_token_encrypted or not bot.refresh_token_encrypted:
            raise RuntimeError("Connected bot is missing encrypted tokens.")
        if "chat:write" not in (bot.scopes or "").split():
            raise RuntimeError("Platform Kick bot has no chat:write permission.")
        if bot.token_expires_at is None or utc(bot.token_expires_at) <= datetime.now(timezone.utc) + timedelta(seconds=60):
            refreshed = await _refresh_kick_tokens(decrypt_token(bot.refresh_token_encrypted))
            bot.access_token_encrypted = encrypt_token(refreshed["access_token"])
            bot.refresh_token_encrypted = encrypt_token(refreshed["refresh_token"])
            bot.token_expires_at = refreshed["expires_at"]
            if refreshed["scopes"] is not None:
                bot.scopes = " ".join(refreshed["scopes"])
            db.commit()
            return refreshed["access_token"], bot.kick_user_id
        return decrypt_token(bot.access_token_encrypted), bot.kick_user_id
