"""Local operator-only diagnostics. No credentials, IDs, or message content printed."""
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sqlalchemy import text


# Fixed queries only; no caller-provided SQL or external endpoints.
CHECKS = {
    "active_streamers": "SELECT count(*) FROM streamers WHERE is_active IS TRUE",
    "active_discord_configured": "SELECT count(*) FROM streamers WHERE is_active IS TRUE AND discord_guild_id IS NOT NULL",
    "active_kick_connected": "SELECT count(*) FROM kick_connections k JOIN streamers s ON s.id=k.streamer_id WHERE s.is_active IS TRUE AND k.is_connected IS TRUE",
    "platform_bot_connected": "SELECT count(*) FROM platform_kick_bots WHERE id=1 AND is_connected IS TRUE",
    "webhook_failed_last_24h": "SELECT count(*) FROM webhook_events WHERE received_at >= now() - interval '24 hours' AND status='failed'",
    "webhook_processing_last_24h": "SELECT count(*) FROM webhook_events WHERE received_at >= now() - interval '24 hours' AND status='processing'",
    "notifications_pending": "SELECT count(*) FROM notification_deliveries WHERE status='pending'",
    "notifications_sending": "SELECT count(*) FROM notification_deliveries WHERE status='sending'",
    "notifications_failed": "SELECT count(*) FROM notification_deliveries WHERE status='failed'",
    "failed_created_last_24h": "SELECT count(*) FROM notification_deliveries WHERE status='failed' AND created_at >= now() - interval '24 hours'",
    "failed_guild_mismatch": "SELECT count(*) FROM notification_deliveries WHERE status='failed' AND last_error = 'Notification guild no longer matches streamer configuration.'",
    "failed_bot_not_connected": "SELECT count(*) FROM notification_deliveries WHERE status='failed' AND last_error = 'Bot is not connected to the configured Discord server.'",
    "failed_channel_unsupported": "SELECT count(*) FROM notification_deliveries WHERE status='failed' AND last_error = 'Configured channel does not support messages.'",
    "failed_discord_forbidden": "SELECT count(*) FROM notification_deliveries WHERE status='failed' AND last_error LIKE '403 Forbidden%'",
    "failed_discord_not_found": "SELECT count(*) FROM notification_deliveries WHERE status='failed' AND last_error LIKE '404 Not Found%'",
}


def collect(engine):
    with engine.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(text("SET LOCAL statement_timeout = '5s'"))
        start = perf_counter()
        conn.execute(text("SELECT 1"))
        ping_ms = (perf_counter()-start)*1000
        counts = {name: conn.execute(text(query)).scalar_one() for name, query in CHECKS.items()}
    return ping_ms, counts


def main():
    try:
        from backend.app.database.connection import engine
        ping_ms, counts = collect(engine)
        print(f"Database: PASS (SELECT 1: {ping_ms:.1f} ms, connection checkout excluded)")
        for name, value in counts.items():
            print(f"{name}: {value}")
        print("Failure categories are based on stored error patterns; other failures may remain unclassified.")
        print("Connected/configured counts are database flags, not external API probes.")
        print("Processing/sending counts can include in-flight or interrupted work; do not blindly replay.")
        print("Read-only check complete. No records changed.")
    except Exception as exc:
        print(f"Operations check failed: {type(exc).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
