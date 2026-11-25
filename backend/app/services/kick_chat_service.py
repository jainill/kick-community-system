from backend.app.services.platform_kick_bot_service import get_platform_bot_token
import aiohttp


KICK_CHAT_URL = "https://api.kick.com/public/v1/chat"


async def send_kick_chat_message(
    access_token: str,
    broadcaster_user_id: int,
    message: str,
    reply_to_message_id: str | None = None,
) -> dict:
    """Send a message to a specific streamer's Kick chat."""

    if not access_token:
        raise ValueError("Kick access token is required.")

    if not broadcaster_user_id:
        raise ValueError("Broadcaster user ID is required.")

    if not isinstance(message, str) or not message.strip():
        raise ValueError("Chat message cannot be empty.")

    message = message.strip()

    if len(message) > 500 or len(message.encode("utf-8")) > 2048:
        raise ValueError("Kick chat message exceeds the API length limit.")

    payload = {
        "type": "bot",
        "content": message,
    }

    if reply_to_message_id:
        payload["reply_to_message_id"] = reply_to_message_id

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    timeout = aiohttp.ClientTimeout(total=15)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.post(
                KICK_CHAT_URL,
                json=payload,
                headers=headers,
            ) as response:
                response_data = await response.json(
                    content_type=None
                )

                if response.status != 200:
                    raise RuntimeError(
                        f"Kick chat send failed with HTTP "
                        f"{response.status}: {response_data}"
                    )

                return response_data

        except aiohttp.ClientError as exc:
            raise RuntimeError(
                "Could not communicate with Kick chat API."
            ) from exc


async def send_kcms_chat_reply(db, broadcaster_user_id: int, message: str) -> dict:
    """Send through the platform-managed KCMSChatBot account, never the streamer."""
    if not broadcaster_user_id:
        raise ValueError("Missing broadcaster user ID.")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Chat message is empty.")
    message = message.strip()
    if len(message) > 500 or len(message.encode("utf-8")) > 2048:
        raise ValueError("Kick chat message exceeds the API length limit.")

    token, bot_user_id = await get_platform_bot_token(db)
    if str(bot_user_id) == str(broadcaster_user_id):
        raise ValueError("Bot account and streamer account must be different.")

    # Tested against Kick through the platform bot test-send endpoint.
    payload = {
        "type": "user",
        "broadcaster_user_id": int(broadcaster_user_id),
        "content": message,
    }
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.post(
                KICK_CHAT_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
            ) as response:
                if response.status not in (200, 201):
                    raise RuntimeError(f"KCMSChatBot message rejected by Kick (HTTP {response.status}).")
                return await response.json(content_type=None)
        except aiohttp.ClientError as exc:
            raise RuntimeError("Unable to reach Kick chat API for KCMSChatBot.") from exc
