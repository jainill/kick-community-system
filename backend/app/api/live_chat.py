"""Streamer dashboard live chat: tenant-scoped and authenticated."""
import logging
import time
from threading import Lock
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.app.api.auth_dependencies import get_current_dashboard_user, require_owner_or_admin
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.streamer import Streamer
from backend.app.models.platform_kick_bot import PlatformKickBot
from backend.app.services.live_chat_store import recent_chat_messages
from backend.app.services.kick_chat_service import send_kcms_chat_reply

router = APIRouter(prefix="/dashboard/live-chat", tags=["Dashboard Live Chat"])
logger = logging.getLogger(__name__)
_send_last = {}
_send_lock = Lock()

class SendChatMessage(BaseModel):
    content: str = Field(min_length=1, max_length=500)

@router.get("/messages")
def get_messages(account: DashboardAccount = Depends(get_current_dashboard_user)):
    return {"messages": recent_chat_messages(account.streamer_id), "retention_minutes": 60}

@router.get("/identity")
def get_chat_identity(account: DashboardAccount = Depends(require_owner_or_admin), db: Session = Depends(get_db)):
    bot = db.query(PlatformKickBot).filter(PlatformKickBot.id == 1, PlatformKickBot.is_connected.is_(True)).first()
    return {"kick_username": bot.kick_username if bot else None}

@router.post("/send")
async def send_message(data: SendChatMessage,
                       account: DashboardAccount = Depends(require_owner_or_admin),
                       db: Session = Depends(get_db)):
    content = data.content.strip()
    if not content or len(content.encode("utf-8")) > 2048:
        raise HTTPException(400, "Message must be 1–500 characters (2048 UTF-8 bytes max).")
    streamer = db.query(Streamer).filter(Streamer.id == account.streamer_id,
                                         Streamer.is_active.is_(True)).first()
    if streamer is None or not streamer.kick_channel_id:
        raise HTTPException(409, "Streamer Kick channel is not connected.")
    # Small per-account cooldown to protect platform bot / prevent duplicate clicking.
    now = time.monotonic()
    key = (account.streamer_id, account.id)
    with _send_lock:
        if now - _send_last.get(key, 0.0) < 3:
            raise HTTPException(429, "Wait 3 seconds before sending another message.")
        _send_last[key] = now
    try:
        await send_kcms_chat_reply(db, int(streamer.kick_channel_id), content)
    except (RuntimeError, ValueError) as exc:
        logger.warning("Dashboard chat send failed: %s", type(exc).__name__)
        raise HTTPException(502, "StreamVoltBot could not send the message. Check the bot connection.") from exc
    return {"success": True}
