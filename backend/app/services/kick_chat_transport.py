"""Loop-owned Kick chat HTTP pool. No shared authorization or cookies."""
import asyncio
from contextlib import asynccontextmanager
import aiohttp

_session = None
_loop = None


def _new_session():
    return aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=15),
        connector=aiohttp.TCPConnector(limit=32, limit_per_host=32, keepalive_timeout=30),
        cookie_jar=aiohttp.DummyCookieJar(),
    )


@asynccontextmanager
async def kick_chat_pool():
    global _session, _loop
    if _session is not None:
        raise RuntimeError("Kick chat pool already started.")
    loop = asyncio.get_running_loop()
    async with _new_session() as session:
        _session, _loop = session, loop
        try:
            yield
        finally:
            _session, _loop = None, None


@asynccontextmanager
async def kick_chat_session():
    # CLI tools and other processes keep working without FastAPI lifespan.
    session = _session
    if session is not None and not session.closed and _loop is asyncio.get_running_loop():
        yield session
    else:
        async with _new_session() as temporary:
            yield temporary
