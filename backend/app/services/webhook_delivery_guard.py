"""Durable at-most-once claim of verified Kick chat events.

Do not store raw chat, usernames or tokens in the delivery ledger. Business
services may commit independently; never blindly retry an uncertain outcome.
"""
from datetime import datetime, timezone, timedelta
from sqlalchemy.exc import IntegrityError
from backend.app.models.webhook_event import WebhookEvent

MAX_EVENT_AGE = timedelta(minutes=15)
MAX_FUTURE_SKEW = timedelta(seconds=60)
EVENT_TYPE = 'chat.message.sent'


def fresh_timestamp(timestamp, now=None):
    if not isinstance(timestamp, str):
        return False
    try:
        stamp = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            return False
        age = (now or datetime.now(timezone.utc)) - stamp
        return -MAX_FUTURE_SKEW <= age <= MAX_EVENT_AGE
    except (ValueError, TypeError, OverflowError):
        return False


def claim_chat_event(db, streamer_id, message_id):
    event = WebhookEvent(streamer_id=streamer_id, event_id=message_id,
                         event_type=EVENT_TYPE, status='processing', payload={},
                         processing_attempts=1, max_attempts=1)
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(WebhookEvent.id).filter_by(streamer_id=streamer_id, event_id=message_id).first()
        if existing is not None:
            return False
        raise
    return True


def finish_chat_event(db, streamer_id, message_id, failed=False):
    row = db.query(WebhookEvent).filter_by(streamer_id=streamer_id, event_id=message_id).first()
    if row:
        row.status = 'failed' if failed else 'processed'
        row.processed_at = datetime.now(timezone.utc)
        row.last_error = 'Chat processing failed; outcome may be partial. See server log.' if failed else None
    db.commit()
