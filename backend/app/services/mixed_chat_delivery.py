"""Opt-in development trial of independently delivered text and HTTPS links.
Never retry a rejected combined message in parts or bypass channel moderation.
"""
import asyncio
import logging
import os
import re
from urllib.parse import urlsplit
from backend.app.services.shop_chat_reply import delivery_ack

logger = logging.getLogger(__name__)
LINK = re.compile(r'(?<!\S)https://[^\s]+', re.IGNORECASE)
MAX_PARTS = 4
PART_GAP_SECONDS = 1.0


class MixedDeliveryStopped(RuntimeError):
    """A multipart attempt ended; replaying it could duplicate prior messages."""


def trial_enabled(streamer, settings):
    return (settings.APP_ENV == 'development' and streamer.slug == 'development'
            and os.environ.get('KCMS_DEV_SPLIT_CHAT_LINKS') == '1')


def message_parts(message):
    """Keep order, exact URL tokens and all non-whitespace text; refuse ambiguous URLs."""
    if not isinstance(message, str) or len(message.strip()) > 500 or len(message.strip().encode('utf-8')) > 2048:
        return [message]
    parts = []
    offset = 0
    links = 0
    for match in LINK.finditer(message):
        url = match.group()
        try:
            parsed = urlsplit(url)
            if (not parsed.hostname or parsed.username or parsed.password or
                url.endswith(('.', ',', ';', '!', '?', ')', ']', '}', '"', "'"))):
                return [message]
            _ = parsed.port
        except ValueError:
            return [message]
        before = message[offset:match.start()].strip()
        if before:
            parts.append(before)
        parts.append(url)
        links += 1
        offset = match.end()
    tail = message[offset:].strip()
    if tail:
        parts.append(tail)
    if not links or len(parts) == 1 or len(parts) > MAX_PARTS:
        return [message]
    # Do not expand a message with other embedded/ambiguous URLs.
    if any(re.search(r'https?://', part, re.I) and not LINK.fullmatch(part) for part in parts):
        return [message]
    return parts


async def send_mixed_reply(send, db, broadcaster_id, message, enabled=False):
    parts = message_parts(message) if enabled else [message]
    if len(parts) == 1:
        return await send(db, broadcaster_id, message)
    for index, part in enumerate(parts):
        if index:
            await asyncio.sleep(PART_GAP_SECONDS)
        try:
            result = await send(db, broadcaster_id, part)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning('Multipart chat stopped at part %s/%s (%s)', index + 1, len(parts), type(exc).__name__)
            raise MixedDeliveryStopped('Multipart chat stopped; no automatic replay.') from exc
        if delivery_ack(result) is not True:
            logger.warning('Multipart chat stopped at part %s/%s: non-delivery or unknown acknowledgement', index + 1, len(parts))
            raise MixedDeliveryStopped('Multipart acknowledgement not confirmed; no automatic replay.')
    return result
