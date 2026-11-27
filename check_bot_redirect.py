from dotenv import dotenv_values
from backend.app.core.config import get_settings

env = dotenv_values(".env")
settings = get_settings()

print(
    "Value in .env:",
    env.get("KICK_BOT_REDIRECT_URI", "MISSING")
)

print(
    "Value loaded by KCMS:",
    getattr(settings, "KICK_BOT_REDIRECT_URI", "NOT DEFINED")
)
