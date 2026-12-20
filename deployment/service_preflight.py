"""Read-only checks for the explicit Altare service controller; no secret output."""
from pathlib import Path
import subprocess


def main():
    from sqlalchemy import text
    from backend.app.core.config import get_settings
    from backend.app.core.production_safety import validate_production_settings
    from backend.app.services.platform_access_security import validate_owner_security
    from backend.app.services.community_registration import public_origin, public_prefix
    from backend.app.services.registration_vpn import vpn_mode
    from backend.app.database.connection import engine

    s = get_settings()
    if s.APP_ENV != "production" or not s.SERVICE_MANAGEMENT_ENABLED:
        raise RuntimeError("Not activated")
    validate_production_settings(s)
    validate_owner_security(s)
    if s.COMMUNITY_WEB_REGISTRATION_ENABLED:
        public_origin(s)
        if public_prefix(s) != "/api/community-registration":
            raise RuntimeError("Invalid registration prefix")
    vpn_mode(s)
    if not s.get_discord_bot_token():
        raise RuntimeError("Discord configuration missing")
    if Path("/root/streamvolt-runtime/service-control/public-origin").read_text().strip() != s.dashboard_url():
        raise RuntimeError("Public origin changed")
    if not Path("/var/www/streamvolt/index.html").is_file():
        raise RuntimeError("Frontend unavailable")
    subprocess.run(["/usr/sbin/nginx", "-t"], timeout=12, check=True, capture_output=True)
    subprocess.run(["/usr/local/bin/cloudflared", "tunnel", "--config",
                    "/root/.cloudflared/streamvolt-production.yml", "ingress", "validate"],
                   timeout=12, check=True, capture_output=True)
    with engine.connect() as conn:
        if conn.execute(text("SELECT 1")).scalar_one() != 1:
            raise RuntimeError("Database unavailable")
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        installed = set(conn.execute(text("SELECT version_num FROM alembic_version")).scalars())
        expected = set(ScriptDirectory.from_config(Config("alembic.ini")).get_heads())
        if installed != expected:
            raise RuntimeError("Migration revision differs")
    print("Read-only production preflight: PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # No exception bodies, database URLs or configuration values on stdout.
        raise SystemExit("Read-only production preflight failed.")
