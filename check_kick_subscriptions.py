import asyncio
import aiohttp

from backend.app.database.connection import SessionLocal
from backend.app.models.streamer import Streamer
from backend.app.services.kick_token_service import get_valid_kick_credentials


async def main():
    db = SessionLocal()
    try:
        streamer = db.query(Streamer).filter(
            Streamer.slug == "development"
        ).first()

        if not streamer or not streamer.kick_channel_id:
            print("Development streamer or Kick channel not configured.")
            return

        credentials = await get_valid_kick_credentials(db, streamer.id)
        if not credentials:
            print("Kick credentials unavailable. Reconnection may be required.")
            return

        url = "https://api.kick.com/public/v1/events/subscriptions"

        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                headers={
                    "Authorization": f"Bearer {credentials['access_token']}",
                    "Accept": "application/json",
                },
                params={"broadcaster_user_id": streamer.kick_channel_id},
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                print("Kick API HTTP status:", response.status)

                if response.status != 200:
                    print("Could not retrieve event subscriptions.")
                    return

                result = await response.json()
                subscriptions = result.get("data", [])

                print("Subscriptions returned:", len(subscriptions))

                for sub in subscriptions:
                    print(
                        "Event:", sub.get("event"),
                        "| Version:", sub.get("version"),
                        "| Method:", sub.get("method"),
                        "| ID:", sub.get("id")
                    )

                if not subscriptions:
                    print("No subscriptions returned for this channel.")

    finally:
        db.close()


asyncio.run(main())
