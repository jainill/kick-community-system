"""Shop-only composition and explicit delivery acknowledgement handling."""
import logging
from backend.app.services.kick_chat_service import KickChatRejected
from backend.app.services.builtin_chat_commands import render_builtin_response
from backend.app.services.public_shop import public_shop_url
from backend.app.services.community_shop_service import get_shop_items

logger = logging.getLogger(__name__)
FALLBACK = "The shop link could not be posted. Ask a community moderator for the Points Shop link."


def fits(text):
    return bool(text.strip()) and len(text) <= 500 and len(text.encode('utf-8')) <= 2048


def compose_shop_reply(db, streamer, settings, builtin, username, argument):
    link = public_shop_url(settings, streamer.slug)
    default = link if link and fits(link) else None
    # The default link response needs no inventory query. A configured template
    # still receives the original {response} and {items} variables.
    if default and (not (builtin or {}).get('response') or (builtin or {}).get('response', '').strip() == '{shop_url}'):
        return default, link
    items = get_shop_items(db, streamer.id)
    fields = {'shop_url': default} if default else {}
    if items:
        fields['items'] = ' | '.join(f'{item.name}: {item.price} points' for item in items[:8])
        base = 'Community shop: ' + fields['items']
    else:
        base = 'The community shop is currently empty.'
    text = render_builtin_response(builtin, base, username, argument, fields)
    if default and link not in text:
        text = text + ' | ' + link if fits(text + ' | ' + link) else default
    if not fits(text):
        text = default or 'The community shop listing is too long. Ask a moderator for available rewards.'
    return text, link if default else None


def delivery_ack(result):
    if not isinstance(result, dict):
        return None
    data = result.get('data')
    if not isinstance(data, dict):
        return None
    sent = data.get('is_sent')
    return sent if type(sent) is bool else None


async def send_shop_reply(send, db, streamer_id, broadcaster_id, text, link):
    """Do not retry uncertain sends or evade link moderation.

    If Kick explicitly reports a non-delivery, one plain informational reply is
    allowed. It contains no URL, altered URL, or encoded URL.
    """
    try:
        result = await send(db=db, broadcaster_user_id=broadcaster_id, message=text)
    except KickChatRejected as exc:
        if exc.status != 400 or not link or link not in text:
            raise
        logger.warning('Shop URL reply rejected (HTTP 400) for streamer %s; sending informational fallback', streamer_id)
        try:
            return await send(db=db, broadcaster_user_id=broadcaster_id, message=FALLBACK)
        except KickChatRejected as fallback_error:
            logger.warning('Shop informational fallback rejected for streamer %s (HTTP %s)', streamer_id, fallback_error.status)
            return None
    ack = delivery_ack(result)
    if ack is True:
        logger.info('Shop chat reply accepted for streamer %s', streamer_id)
    elif ack is False:
        logger.warning('Shop chat reply explicitly not sent by Kick for streamer %s', streamer_id)
        if link and link in text:
            fallback = await send(db=db, broadcaster_user_id=broadcaster_id, message=FALLBACK)
            logger.warning('Shop plain-text fallback for streamer %s: acknowledgement=%s', streamer_id, delivery_ack(fallback))
    else:
        logger.warning('Shop chat reply acknowledgement unavailable for streamer %s; not retried', streamer_id)
    return result
