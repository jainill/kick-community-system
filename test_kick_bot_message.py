import asyncio

from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer
from backend.app.services.kick_token_service import get_valid_kick_credentials
from backend.app.services.kick_chat_service import send_kick_chat_message


async def main():
    db = SessionLocal()
    try:
        streamer = db.query(Streamer).filter(
            Streamer.slug == "development"
        ).first()

        if not streamer or not streamer.kick_channel_id:
            print("ERROR: Development Kick channel not configured.")
            return

        credentials = await get_valid_kick_credentials(db, streamer.id)

        if not credentials:
            print("ERROR: Kick connection unavailable.")
            return

        try:
            result = await send_kick_chat_message(
                access_token=credentials["access_token"],
                broadcaster_user_id=int(streamer.kick_channel_id),
                message="KCMS bot connection test.",
            )
            print("SUCCESS: Kick accepted the bot message.")
            print("Response type:", type(result).__name__)
        except Exception as exc:
            print("BOT MESSAGE ERROR:", str(exc)[:500])

    finally:
        db.close()


asyncio.run(main())
