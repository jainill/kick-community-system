
from backend.app.core.config import get_settings
from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer


settings = get_settings()
db = SessionLocal()

try:
    guild_id = str(settings.get_discord_guild_id())

    streamer = (
        db.query(Streamer)
        .filter(Streamer.slug == "development")
        .first()
    )

    if streamer:
        streamer.discord_guild_id = guild_id
        print("Development streamer already exists. Configuration updated.")
    else:
        streamer = Streamer(
            name="Development Streamer",
            slug="development",
            discord_guild_id=guild_id,
            is_active=True,
        )

        db.add(streamer)
        print("Development streamer created.")

    db.commit()

    print(f"Streamer ID: {streamer.id}")
    print(f"Discord Guild ID: {streamer.discord_guild_id}")

except Exception:
    db.rollback()
    raise

finally:
    db.close()
