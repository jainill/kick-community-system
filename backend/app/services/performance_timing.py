"""Ephemeral, privacy-safe timing for the existing synchronous webhook path."""
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter
import logging

logger = logging.getLogger("uvicorn.error.kcms.performance")
_current = ContextVar("kcms_webhook_timing", default=None)
_FIELDS = ("signature", "streamer_lookup", "claim", "dispatch", "economy_rewards", "bot_token", "kick_api", "finish")


@contextmanager
def webhook_timing():
    started = perf_counter()
    values = {}
    token = _current.set(values)
    try:
        yield
    finally:
        _current.reset(token)
        total = (perf_counter() - started) * 1000
        # Only replies or slow events; do not log usernames, message content,
        # event IDs, credentials, payloads or exception details.
        if "kick_api" in values or "bot_token" in values or total >= 500:
            fields = " ".join(f"{name}_ms={values[name]:.1f}" for name in _FIELDS if name in values)
            logger.info("KCMS webhook total_ms=%.1f %s", total, fields)


@contextmanager
def timed_stage(name):
    if name not in _FIELDS:
        raise ValueError("Unknown timing stage")
    started = perf_counter()
    try:
        yield
    finally:
        elapsed = (perf_counter() - started) * 1000
        values = _current.get()
        if values is not None:
            values[name] = values.get(name, 0.0) + elapsed
