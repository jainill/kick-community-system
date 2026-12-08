"""Development single-worker scheduler for opted-in timed commands.

Runs inside the single FastAPI worker during local development. Do not run
multiple API workers with this scheduler enabled: each process has its own
in-memory schedule and would send duplicate announcements.
"""
import asyncio
import logging
import re
import time

from backend.app.database.connection import SessionLocal
from backend.app.models.chat_command import ChatCommand
from backend.app.models.streamer import Streamer
from backend.app.services.kick_chat_service import send_kcms_chat_reply
from backend.app.services.live_feature_policy import live_enabled
from backend.app.core.config import get_settings
from backend.app.services.mixed_chat_delivery import send_mixed_reply, trial_enabled, MixedDeliveryStopped

logger = logging.getLogger(__name__)
_next = {}
RETRY_SECONDS = 30


def next_due(schedule, command_id, minutes, now):
    """Schedule a timer from now when first seen or when its interval changes."""
    prior = schedule.get(command_id)
    if prior is None or prior[0] != minutes:
        due = now + minutes * 60
        schedule[command_id] = (minutes, due)
        return due
    return prior[1]


def timer_content(response):
    """Remove viewer-only placeholders from announcements without evaluating text."""
    return re.sub(r'\{(?:username|points|args|command)\}', '', response or '').strip()


async def run_timers():
    while True:
        try:
            await asyncio.sleep(10)
            db = SessionLocal()
            try:
                now = time.monotonic()
                enabled = db.query(ChatCommand, Streamer).join(
                    Streamer, Streamer.id == ChatCommand.streamer_id
                ).filter(
                    ChatCommand.enabled.is_(True),
                    Streamer.is_active.is_(True),
                    Streamer.kick_channel_id.isnot(None),
                ).all()
                active = set()
                for cmd, streamer in enabled:
                    if not live_enabled(db, streamer.id, "commands"):
                        continue
                    options = cmd.options or {}
                    seconds = options.get('timer_seconds', (options.get('timer_minutes') or 0)*60)
                    if not isinstance(seconds, int) or seconds < 30 or seconds > 86400:
                        continue
                    minutes = seconds / 60
                    if minutes <= 0:
                        continue
                    active.add(cmd.id)
                    due = next_due(_next, cmd.id, minutes, now)
                    if now < due:
                        continue
                    content = timer_content(cmd.response)
                    if not content:
                        # Empty scheduled messages do not make external API calls.
                        _next[cmd.id] = (minutes, now + minutes * 60)
                        continue
                    try:
                        if trial_enabled(streamer, get_settings()):
                            await send_mixed_reply(send_kcms_chat_reply, db, int(streamer.kick_channel_id), content, enabled=True)
                        else:
                            await send_kcms_chat_reply(db, int(streamer.kick_channel_id), content)
                    except asyncio.CancelledError:
                        raise
                    except MixedDeliveryStopped:
                        # Never replay already accepted parts within this timer cycle.
                        _next[cmd.id] = (minutes, now + minutes * 60)
                        logger.warning('Multipart timed command stopped for command %s; no retry this cycle', cmd.id)
                    except Exception:
                        # An API outage shouldn't suppress announcements for a full
                        # interval. Retry later; never spam in the 10s polling loop.
                        _next[cmd.id] = (minutes, now + RETRY_SECONDS)
                        logger.exception('Timed command delivery failed for command %s', cmd.id)
                    else:
                        _next[cmd.id] = (minutes, now + minutes * 60)
                for old in set(_next) - active:
                    _next.pop(old, None)
            finally:
                db.close()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception('Custom command timer loop error')
