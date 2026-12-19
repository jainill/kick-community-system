"""Platform Owner-only OAuth for a distinct Kick chat account."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from backend.app.api.platform_auth_dependencies import get_current_platform_account
from backend.app.core.config import get_settings
from backend.app.database.dependencies import get_db
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.streamer import Streamer
from backend.app.models.platform_kick_bot import PlatformKickBot, PlatformKickBotOAuthState
from backend.app.services.kick_oauth_service import generate_pkce_pair
from backend.app.services.kick_api_service import exchange_authorization_code, get_authenticated_kick_account
from backend.app.services.platform_kick_bot_service import get_platform_bot_token, utc
from backend.app.services.token_encryption import encrypt_token, decrypt_token

router = APIRouter(prefix="/platform/kick-bot", tags=["Platform Kick Bot"])
SCOPES = ["user:read", "channel:read", "chat:write"]


def require_configuration():
    settings = get_settings()
    if not (settings.KICK_CLIENT_ID and settings.KICK_CLIENT_SECRET and settings.KICK_REDIRECT_URI and settings.KICK_TOKEN_ENCRYPTION_KEY):
        raise HTTPException(503, "Configure Kick OAuth credentials before connecting a bot.")
    bot_redirect = getattr(settings, "KICK_BOT_REDIRECT_URI", None)
    if not bot_redirect or not bot_redirect.endswith("/platform/kick-bot/callback"):
        raise HTTPException(503, "Configure KICK_BOT_REDIRECT_URI for the bot OAuth callback.")
    return settings


@router.get("/status")
def status(account: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    bot = db.query(PlatformKickBot).filter(PlatformKickBot.id == 1).first()
    return {"connected": bool(bot and bot.is_connected),
            "kick_username": bot.kick_username if bot and bot.is_connected else None,
            "scopes": (bot.scopes or "").split() if bot and bot.is_connected else []}


@router.post("/refresh-identity")
async def refresh_identity(account: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    """Explicit owner action; verify the same numeric identity before updating its display name."""
    try:
        token, expected_id = await get_platform_bot_token(db)
        identity = await get_authenticated_kick_account(token)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(502, "Could not verify the connected Kick bot identity.") from exc
    if str(identity["kick_user_id"]) != str(expected_id):
        raise HTTPException(409, "Kick identity mismatch. No username updated.")
    bot = db.query(PlatformKickBot).filter(PlatformKickBot.id == 1).with_for_update().populate_existing().first()
    if not bot or not bot.is_connected or str(bot.kick_user_id) != str(expected_id):
        db.rollback()
        raise HTTPException(409, "Bot connection changed. Retry identity refresh.")
    bot.kick_username = identity["kick_username"]
    db.commit()
    return {"connected": True, "kick_username": identity["kick_username"]}


@router.post("/authorize")
def authorize(account: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    settings = require_configuration()
    verifier, challenge = generate_pkce_pair()
    state = secrets.token_urlsafe(32)
    db.add(PlatformKickBotOAuthState(
        platform_account_id=account.id,
        state_hash=hashlib.sha256(state.encode()).hexdigest(),
        verifier_encrypted=encrypt_token(verifier),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    ))
    db.commit()
    params = {"client_id": settings.KICK_CLIENT_ID, "response_type": "code",
              "redirect_uri": settings.KICK_BOT_REDIRECT_URI,
              "scope": " ".join(SCOPES), "state": state,
              "code_challenge": challenge, "code_challenge_method": "S256"}
    return {"authorization_url": "https://id.kick.com/oauth/authorize?" + urlencode(params)}


@router.get("/callback")
async def callback(code: str | None = Query(default=None), state: str | None = Query(default=None),
                   error: str | None = Query(default=None),
                   account: PlatformAccount = Depends(get_current_platform_account),
                   db: Session = Depends(get_db)):
    settings = require_configuration()
    if error:
        raise HTTPException(400, "Kick authorization cancelled.")
    if not code or not state or len(code) > 4096 or len(state) > 256:
        raise HTTPException(400, "Invalid Kick authorization callback.")
    record = db.query(PlatformKickBotOAuthState).filter(
        PlatformKickBotOAuthState.state_hash == hashlib.sha256(state.encode()).hexdigest()
    ).with_for_update().first()
    if record is None or record.platform_account_id != account.id:
        db.rollback()
        raise HTTPException(403, "Bot OAuth state does not match the Platform Owner.")
    if utc(record.expires_at) < datetime.now(timezone.utc):
        db.delete(record)
        db.commit()
        raise HTTPException(400, "Bot OAuth state expired. Start again.")
    verifier = decrypt_token(record.verifier_encrypted)
    db.delete(record)
    db.commit()  # One-time state: consumed before token exchange.
    try:
        tokens = await exchange_authorization_code(code, verifier, redirect_uri=settings.KICK_BOT_REDIRECT_URI)
        if not set(SCOPES).issubset(set(tokens["scopes"])):
            raise ValueError("Kick did not grant all bot account permissions.")
        identity = await get_authenticated_kick_account(tokens["access_token"])
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(502, str(exc)) from exc

    # Refuse to replace a streamer connection with its own broadcaster account.
    if db.query(Streamer).filter(Streamer.kick_channel_id == identity["kick_user_id"]).first():
        raise HTTPException(409, "This Kick account is linked as a streamer. Sign into the separate StreamVoltBot account.")
    bot = db.query(PlatformKickBot).filter(PlatformKickBot.id == 1).with_for_update().first()
    if bot is None:
        bot = PlatformKickBot(id=1)
        db.add(bot)
    bot.kick_user_id = identity["kick_user_id"]
    bot.kick_username = identity["kick_username"]
    bot.access_token_encrypted = encrypt_token(tokens["access_token"])
    bot.refresh_token_encrypted = encrypt_token(tokens["refresh_token"])
    bot.token_expires_at = tokens["expires_at"]
    bot.scopes = " ".join(tokens["scopes"])
    bot.is_connected = True
    db.commit()
    return RedirectResponse(f"{get_settings().dashboard_url()}/platform/settings/kick-bot", status_code=303)


@router.post("/disconnect")
def disconnect(account: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    bot = db.query(PlatformKickBot).filter(PlatformKickBot.id == 1).first()
    if bot:
        bot.access_token_encrypted = None
        bot.refresh_token_encrypted = None
        bot.token_expires_at = None
        bot.scopes = None
        bot.is_connected = False
        db.commit()
    return {"message": "Platform Kick bot disconnected."}


@router.post("/test-send/{streamer_id}")
async def test_send(streamer_id: int, account: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    """Send one fixed test message; never automatically fall back to streamer identity."""
    streamer = db.query(Streamer).filter(Streamer.id == streamer_id, Streamer.is_active.is_(True)).first()
    if not streamer or not streamer.kick_channel_id:
        raise HTTPException(404, "Active streamer Kick channel not found.")
    try:
        token, bot_user_id = await get_platform_bot_token(db)
        if bot_user_id == streamer.kick_channel_id:
            raise ValueError("Bot and streamer accounts must be different.")
        # Existing send service uses type='bot'; a dedicated user account must use type='user'.
        # For this controlled test use a separate request rather than modifying existing behavior.
        import aiohttp
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
            async with session.post("https://api.kick.com/public/v1/chat",
                json={"type": "user", "broadcaster_user_id": int(streamer.kick_channel_id), "content": "StreamVoltBot connectivity test."},
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}) as response:
                if response.status not in (200, 201):
                    raise RuntimeError(f"Kick rejected the bot-account message (HTTP {response.status}).")
        return {"success": True, "message": "Kick accepted one bot-account test message."}
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(502, str(exc)) from exc
