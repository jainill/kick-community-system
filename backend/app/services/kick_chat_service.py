from backend.app.services.platform_kick_bot_service import get_platform_bot_token
import aiohttp
from backend.app.services.kick_chat_transport import kick_chat_session
from backend.app.services.performance_timing import timed_stage


KICK_CHAT_URL = "https://api.kick.com/public/v1/chat"


class KickChatRejected(RuntimeError):
    """Explicit HTTP rejection; preserve existing RuntimeError contract."""
    def __init__(self, status: int, code: str | None = None):
        self.status = status
        # Only expose explicitly recognized, non-sensitive provider codes.
        self.code = "MAX_SPECIAL_CHARS_ERROR" if code == "MAX_SPECIAL_CHARS_ERROR" else None
        detail = f" [{self.code}]" if self.code else ""
        super().__init__(f"StreamVoltBot message rejected by Kick (HTTP {status}).{detail}")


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

    async with kick_chat_session() as session:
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
    """Send through the platform-managed StreamVoltBot account, never the streamer."""
    if not broadcaster_user_id:
        raise ValueError("Missing broadcaster user ID.")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("Chat message is empty.")
    message = message.strip()
    if len(message) > 500 or len(message.encode("utf-8")) > 2048:
        raise ValueError("Kick chat message exceeds the API length limit.")

    with timed_stage("bot_token"):
        token, bot_user_id = await get_platform_bot_token(db)
    if str(bot_user_id) == str(broadcaster_user_id):
        raise ValueError("Bot account and streamer account must be different.")

    # Tested against Kick through the platform bot test-send endpoint.
    payload = {
        "type": "user",
        "broadcaster_user_id": int(broadcaster_user_id),
        "content": message,
    }
    with timed_stage("kick_api"):
        async with kick_chat_session() as session:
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
                        # Diagnostics only: never log raw response bodies or tokens,
                        # and never retry or change message delivery on rejection.
                        code = None
                        try:
                            error_data = await response.json(content_type=None)
                            if isinstance(error_data, dict) and error_data.get("data") == "MAX_SPECIAL_CHARS_ERROR":
                                code = "MAX_SPECIAL_CHARS_ERROR"
                        except (ValueError, UnicodeError, aiohttp.ClientError, TimeoutError):
                            pass
                        raise KickChatRejected(response.status, code)
                    return await response.json(content_type=None)
            except aiohttp.ClientError as exc:
                raise RuntimeError("Unable to reach Kick chat API for StreamVoltBot.") from exc
