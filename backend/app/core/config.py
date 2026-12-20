
import os
from pathlib import Path
from functools import lru_cache

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL
from urllib.parse import urlsplit


BASE_DIR = Path(__file__).resolve().parents[3]


def get_env_file() -> Path:
    env_file = os.getenv("KICK_CM_ENV_FILE")

    if env_file:
        path = Path(env_file)
        return path if path.is_absolute() else BASE_DIR / path

    return BASE_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=get_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    APP_ENV: str = "development"
    DASHBOARD_PUBLIC_URL: str | None = None
    DASHBOARD_CORS_ORIGINS: str | None = None

    def dashboard_url(self):
        value = self.DASHBOARD_PUBLIC_URL or ("http://localhost:5173" if self.APP_ENV == "development" else "")
        return self._validate_origin(value)

    def _validate_origin(self, value):
        value = value.strip().rstrip("/")
        p = urlsplit(value)
        if (p.scheme not in ("http", "https") or not p.hostname or p.username or p.password
                or p.path or p.query or p.fragment or any(c.isspace() for c in value)):
            raise ValueError("Dashboard URL must be an HTTP(S) origin without a path")
        if self.APP_ENV == "production" and (p.scheme != "https" or p.hostname in ("localhost", "127.0.0.1", "::1")):
            raise ValueError("Production dashboard requires a public HTTPS origin")
        return value

    def cors_origins(self):
        urls = [self.dashboard_url()]
        if self.APP_ENV == "development":
            urls.extend(["http://localhost:5173", "http://127.0.0.1:5173"])
        if self.DASHBOARD_CORS_ORIGINS:
            urls.extend(self._validate_origin(x) for x in self.DASHBOARD_CORS_ORIGINS.split(","))
        if self.APP_ENV == "production" and not self.DASHBOARD_SESSION_HTTPS_ONLY:
            raise ValueError("Production requires secure session cookies")
        return list(dict.fromkeys(urls))

    DB_USER: str
    DB_PASSWORD: SecretStr
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str

    DISCORD_BOT_TOKEN: SecretStr | None = None
    DISCORD_GUILD_ID: int | None = None
    COMMUNITY_OWNER_ROLE_ID: int | None = None
    COMMUNITY_ADMIN_ROLE_ID: int | None = None
    COMMUNITY_MODERATOR_ROLE_ID: int | None = None

    KICK_CLIENT_ID: str | None = None
    KICK_CLIENT_SECRET: SecretStr | None = None
    KICK_REDIRECT_URI: str | None = None
    KICK_BOT_REDIRECT_URI: str | None = None
    KICK_TOKEN_ENCRYPTION_KEY: SecretStr | None = None

    # Discord OAuth is reserved for future server connection onboarding.
    DISCORD_CLIENT_ID: str | None = None
    DISCORD_CLIENT_SECRET: SecretStr | None = None
    DISCORD_REDIRECT_URI: str | None = None

    # Streamer dashboard sessions.
    DASHBOARD_SESSION_SECRET: SecretStr | None = None
    DASHBOARD_SESSION_HTTPS_ONLY: bool = True
    DASHBOARD_SESSION_MAX_AGE: int = 86400

    # Separate Platform Owner sessions.
    PLATFORM_SESSION_SECRET: SecretStr | None = None
    PLATFORM_SESSION_MAX_AGE: int = 86400
    PLATFORM_IP_ALLOWLIST: str | None = None
    PLATFORM_EMAIL_USERNAME: str | None = None
    PLATFORM_EMAIL_RECIPIENT: str | None = None
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_SECURITY: str = "starttls"
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_FROM: str | None = None
    OWNER_EMAIL_LOGIN_ALERTS: bool = False
    OWNER_EMAIL_SECURITY_ALERTS: bool = False
    COMMUNITY_VPN_MODE: str = "disabled"
    PROXYCHECK_API_KEY: SecretStr | None = None

    # Optional IP security records; separate encryption key, disabled by default.
    COMMUNITY_WEB_REGISTRATION_ENABLED: bool = False
    # Legacy name: True selects the one-submit Discord-issued private link.
    COMMUNITY_REGISTRATION_BOT_CONFIRMATION: bool = True
    # False preserves direct backend HTTPS deployments; True uses Nginx /api.
    COMMUNITY_REGISTRATION_BEHIND_API_PROXY: bool = False
    COMMUNITY_REGISTRATION_ORIGIN: str | None = None
    # Enable only after documented privacy review confirms no separate consent is required.
    COMMUNITY_REGISTRATION_BROWSER_RECOGNITION_ENABLED: bool = False
    COMMUNITY_REGISTRATION_IP_ENABLED: bool = False
    COMMUNITY_REGISTRATION_IP_KEY: SecretStr | None = None

    OWNER_LOGIN_IP_ENABLED: bool = False
    OWNER_LOGIN_IP_KEY: SecretStr | None = None

    # Explicit opt-in; only the fixed Altare controller is supported.
    SERVICE_MANAGEMENT_ENABLED: bool = False

    @field_validator("APP_ENV")
    @classmethod
    def validate_environment(cls, value):
        value = value.strip().lower()

        if value not in ("development", "production"):
            raise ValueError("APP_ENV must be development or production.")

        return value

    @property
    def database_url(self):
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.DB_USER,
            password=self.DB_PASSWORD.get_secret_value(),
            host=self.DB_HOST,
            port=self.DB_PORT,
            database=self.DB_NAME,
        )

    def get_discord_bot_token(self):
        return (
            self.DISCORD_BOT_TOKEN.get_secret_value()
            if self.DISCORD_BOT_TOKEN
            else None
        )

    def get_kick_token_encryption_key(self):
        if not self.KICK_TOKEN_ENCRYPTION_KEY:
            raise RuntimeError(
                "KICK_TOKEN_ENCRYPTION_KEY is required for Kick token encryption."
            )

        return self.KICK_TOKEN_ENCRYPTION_KEY.get_secret_value()

    def get_discord_guild_id(self):
        if self.DISCORD_GUILD_ID:
            return self.DISCORD_GUILD_ID

        if self.APP_ENV == "development":
            print(
                "WARNING: DISCORD_GUILD_ID is missing. "
                "Using the previous development server ID."
            )
            return 1570708599720902678

        # Guild association for production routing comes from the tenant database.
        # This optional value only adds a fast guild-specific command sync.
        return None

    def safe_summary(self):
        return {
            "environment": self.APP_ENV,
            "database_host": self.DB_HOST,
            "database_name": self.DB_NAME,
            "discord_configured": bool(self.DISCORD_BOT_TOKEN),
            "discord_guild_configured": bool(self.DISCORD_GUILD_ID),
            "kick_encryption_configured": bool(
                self.KICK_TOKEN_ENCRYPTION_KEY
            ),
            "dashboard_session_configured": bool(
                self.DASHBOARD_SESSION_SECRET
            ),
            "platform_session_configured": bool(
                self.PLATFORM_SESSION_SECRET
            ),
        }


@lru_cache
def get_settings():
    return Settings()
