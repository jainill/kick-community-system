"""Development single-worker scheduler for opted-in timed commands."""
import asyncio
import logging
import time
from backend.app.database.connection import SessionLocal
from backend.app.models.chat_command import ChatCommand
from backend.app.models.streamer import Streamer
from backend.app.services.kick_chat_service import send_kcms_chat_reply

logger=logging.getLogger(__name__)
_next={}

async def run_timers():
    while True:
        try:
            await asyncio.sleep(10)
            db=SessionLocal()
            try:
                now=time.monotonic()
                enabled=db.query(ChatCommand,Streamer).join(Streamer,Streamer.id==ChatCommand.streamer_id).filter(
                    ChatCommand.enabled.is_(True),Streamer.is_active.is_(True),Streamer.kick_channel_id.isnot(None)
                ).all()
                active=set()
                for cmd,streamer in enabled:
                    minutes=int((cmd.options or {}).get('timer_minutes') or 0)
                    if minutes<1:continue
                    active.add(cmd.id)
                    due=_next.setdefault(cmd.id,now+minutes*60)
                    if now<due:continue
                    _next[cmd.id]=now+minutes*60
                    # Timed announcements don't interpolate member-only variables.
                    import re
                    content=re.sub(r'\{(?:username|points|args|command)\}','',cmd.response or '').strip()
                    if content:
                        try: await send_kcms_chat_reply(db,int(streamer.kick_channel_id),content)
                        except Exception: logger.exception('Timed command delivery failed for command %s',cmd.id)
                for old in set(_next)-active:_next.pop(old,None)
            finally:db.close()
        except asyncio.CancelledError:raise
        except Exception:logger.exception('Custom command timer loop error')
