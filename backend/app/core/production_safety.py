"""Production-only startup and browser request safeguards; no secret logging."""
from urllib.parse import urlsplit
from cryptography.fernet import Fernet
from sqlalchemy import text


def validate_production_settings(settings):
    if settings.APP_ENV != "production":
        return
    errors = []
    try:
        settings.cors_origins()
    except (ValueError, TypeError):
        errors.append("Dashboard HTTPS origins and secure cookies")
    secrets = []
    for name in ("DASHBOARD_SESSION_SECRET", "PLATFORM_SESSION_SECRET"):
        value = getattr(settings, name, None)
        raw = value.get_secret_value() if value else ""
        if len(raw) < 32:
            errors.append(name + " (minimum 32 characters)")
        secrets.append(raw)
    if secrets[0] and secrets[0] == secrets[1]:
        errors.append("Dashboard and platform session secrets must differ")
    for name in ("DASHBOARD_SESSION_MAX_AGE", "PLATFORM_SESSION_MAX_AGE"):
        if getattr(settings, name) <= 0:
            errors.append(name + " must be positive")
    try:
        Fernet(settings.get_kick_token_encryption_key().encode())
    except (ValueError, TypeError, RuntimeError):
        errors.append("KICK_TOKEN_ENCRYPTION_KEY must be a valid Fernet key")
    for name in ("KICK_REDIRECT_URI", "KICK_BOT_REDIRECT_URI", "DISCORD_REDIRECT_URI"):
        value = getattr(settings, name, None)
        if value:
            try:
                parsed = urlsplit(value)
                if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                        or parsed.password or parsed.fragment or parsed.hostname in
                        ("localhost", "127.0.0.1", "::1")):
                    errors.append(name + " must be a public HTTPS URL")
            except ValueError:
                errors.append(name + " must be a valid HTTPS URL")
    if getattr(settings, "OWNER_LOGIN_IP_ENABLED", False):
        try:
            Fernet(settings.OWNER_LOGIN_IP_KEY.get_secret_value().encode())
        except (ValueError, TypeError, AttributeError):
            errors.append("OWNER_LOGIN_IP_KEY must be a valid separate Fernet key")
    if errors:
        raise RuntimeError("Production configuration rejected: " + "; ".join(errors))


def production_request_allowed(method, path, origin, allowed_origins):
    # The Discord bot invokes the registration service directly. The legacy HTTP
    # endpoint accepts caller-supplied identity and must not be public in production.
    path = path.rstrip("/")
    if path == "/users/register" and method == "POST":
        return False
    if method in {"GET", "HEAD", "OPTIONS"}:
        return True
    if method == "POST" and path == "/community-registration/complete":
        # Registration handler independently requires its configured HTTPS origin and verified session.
        return True
    if method == "POST" and path == "/webhooks/kick":
        # Existing cryptographic signature and replay verification still runs.
        return True
    return origin is not None and origin in allowed_origins


def readiness_status(engine, timer_task):
    # Read-only probe, never return raw exceptions, URLs or connection settings.
    database_ok = False
    try:
        with engine.connect() as conn:
            database_ok = conn.execute(text("SELECT 1")).scalar_one() == 1
    except Exception:
        pass
    timer_ok = timer_task is not None and not timer_task.done()
    return {"status": "ready" if database_ok and timer_ok else "not_ready",
            "database": "up" if database_ok else "down",
            "timer": "running" if timer_ok else "stopped"}
