"""Production single-scheduler safety fence; not a distributed delivery guarantee."""
import asyncio
import logging
from contextlib import contextmanager
from sqlalchemy import text

logger = logging.getLogger(__name__)
# Reserved KCMS database-local advisory lock. Do not reuse for another purpose.
LOCK_KEY = 0x4B434D5354494D45
CHECK_SECONDS = 5

class TimerFence:
    def __init__(self, conn, pid):
        self.conn, self.pid = conn, pid

    def held(self):
        # Check the original server session and its actual lock ownership.
        if self.conn.invalidated or self.conn.closed:
            return False
        return bool(self.conn.execute(text("""SELECT pg_backend_pid() = :pid AND EXISTS (
            SELECT 1 FROM pg_locks WHERE locktype = 'advisory' AND granted
              AND pid = pg_backend_pid() AND objsubid = 1
              AND classid::bigint = :hi AND objid::bigint = :lo
        )"""), {"pid": self.pid, "hi": LOCK_KEY >> 32,
                  "lo": LOCK_KEY & 0xffffffff}).scalar_one())

@contextmanager
def timer_process_guard(engine, production):
    if not production:
        yield None
        return
    conn = None
    try:
        conn = engine.connect()
        conn = conn.execution_options(isolation_level="AUTOCOMMIT")
        acquired = conn.execute(text("SELECT pg_try_advisory_lock(:key)"),
                                {"key": LOCK_KEY}).scalar_one()
        if not acquired:
            raise RuntimeError("Production timer scheduler already active; use one API worker.")
        pid = conn.execute(text("SELECT pg_backend_pid()")).scalar_one()
        yield TimerFence(conn, pid)
    finally:
        if conn is not None:
            # Discard the physical connection, never return a session-level lock
            # to the SQLAlchemy pool. PostgreSQL releases locks on disconnect.
            try:
                conn.invalidate()
            finally:
                conn.close()

async def guarded_timer_loop(run_timers, fence):
    if fence is None:
        await run_timers()
        return
    worker = asyncio.create_task(run_timers())
    try:
        while True:
            done, _ = await asyncio.wait({worker}, timeout=CHECK_SECONDS)
            if done:
                await worker
                return
            try:
                held = fence.held()
            except Exception:
                held = False
            if not held:
                logger.error("Production timer fence lost; scheduler stopped. Restart required.")
                return
    finally:
        worker.cancel()
        try:
            await worker
        except asyncio.CancelledError:
            pass
