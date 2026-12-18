"""Bounded, process-local recent Kick chat. No persistent chat surveillance."""
from collections import defaultdict, deque
from datetime import datetime, timezone, timedelta
from threading import Lock

_messages = defaultdict(lambda: deque(maxlen=200))
_lock = Lock()
_ttl = timedelta(minutes=60)


def record_chat_message(streamer_id: int, payload: dict, message_id: str | None):
    sender = payload.get("sender") or {}
    content = payload.get("content")
    if not isinstance(content, str) or not content.strip():
        return
    now = datetime.now(timezone.utc)
    event = {
        "id": str(message_id) if message_id else f"{now.timestamp()}:{sender.get('user_id', '')}",
        "username": str(sender.get("username") or "Unknown")[:100],
        "content": content[:2000],
        "created_at": now.isoformat(),
    }
    with _lock:
        messages = _messages[int(streamer_id)]
        if any(m["id"] == event["id"] for m in messages):
            return
        messages.append(event)
        _prune(messages, now)


def _prune(messages, now):
    cutoff = now - _ttl
    while messages and datetime.fromisoformat(messages[0]["created_at"]) < cutoff:
        messages.popleft()


def recent_chat_messages(streamer_id: int, limit: int = 100):
    with _lock:
        messages = _messages.get(int(streamer_id))
        if not messages:
            return []
        _prune(messages, datetime.now(timezone.utc))
        return list(messages)[-limit:]


def forget_streamer(streamer_id: int):
    with _lock:
        _messages.pop(int(streamer_id), None)
