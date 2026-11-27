import asyncio
import aiohttp

from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer
from backend.app.services.kick_token_service import get_valid_kick_credentials


async def main():
    db = SessionLocal()

    try:
        streamer = db.query(Streamer).filter(
            Streamer.slug == "development",
            Streamer.is_active.is_(True),
        ).first()

        if not streamer or not streamer.kick_channel_id:
            print("ERROR: Development streamer has no Kick channel.")
            return

        credentials = await get_valid_kick_credentials(db, streamer.id)

        if not credentials:
            print("ERROR: Kick account is not connected.")
            return

        payload = {
            "broadcaster_user_id": int(streamer.kick_channel_id),
            "method": "webhook",
            "events": [
                {"name": "chat.message.sent", "version": 1}
            ],
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://api.kick.com/public/v1/events/subscriptions",
                json=payload,
                headers={
                    "Authorization": f"Bearer {credentials['access_token']}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                print("Kick API HTTP status:", response.status)

                result = await response.json(content_type=None)

                if response.status not in (200, 201):
                    print("Subscription creation failed.")
                    print("Message:", result.get("message", "No message"))
                    return

                print("Subscription response:")
                print("Message:", result.get("message", "No message"))

                for event in result.get("data", []):
                    print(
                        "Event:", event.get("name", event.get("event")),
                        "| Version:", event.get("version"),
                        "| ID:", event.get("subscription_id", event.get("id")),
                        "| Error:", event.get("error"),
                    )

                print("Request completed. Do not submit it again yet.")

    finally:
        db.close()


asyncio.run(main())
