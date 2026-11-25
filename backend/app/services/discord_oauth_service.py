
from urllib.parse import urlencode

import aiohttp

from backend.app.core.config import get_settings


DISCORD_AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
DISCORD_TOKEN_URL = "https://discord.com/api/oauth2/token"
DISCORD_USER_URL = "https://discord.com/api/v10/users/@me"


def get_discord_oauth_config():
    settings = get_settings()

    if not settings.DISCORD_CLIENT_ID:
        raise RuntimeError("DISCORD_CLIENT_ID is not configured.")

    if not settings.DISCORD_CLIENT_SECRET:
        raise RuntimeError("DISCORD_CLIENT_SECRET is not configured.")

    if not settings.DISCORD_REDIRECT_URI:
        raise RuntimeError("DISCORD_REDIRECT_URI is not configured.")

    return settings


def build_discord_authorization_url(state: str) -> str:
    settings = get_discord_oauth_config()

    params = {
        "client_id": settings.DISCORD_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": settings.DISCORD_REDIRECT_URI,
        "scope": "identify",
        "state": state,
    }

    return f"{DISCORD_AUTHORIZE_URL}?{urlencode(params)}"


async def exchange_discord_code(code: str) -> dict:
    if not code:
        raise ValueError("Discord authorization code is missing.")

    settings = get_discord_oauth_config()

    payload = {
        "client_id": settings.DISCORD_CLIENT_ID,
        "client_secret": settings.DISCORD_CLIENT_SECRET.get_secret_value(),
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": settings.DISCORD_REDIRECT_URI,
    }

    timeout = aiohttp.ClientTimeout(total=20)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(
            DISCORD_TOKEN_URL,
            data=payload,
            headers={"Accept": "application/json"},
        ) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Discord token exchange failed with HTTP {response.status}."
                )

            token_data = await response.json()

    access_token = token_data.get("access_token")

    if not isinstance(access_token, str) or not access_token:
        raise RuntimeError("Discord did not return a valid access token.")

    return token_data


async def get_discord_user(access_token: str) -> dict:
    if not access_token:
        raise ValueError("Discord access token is missing.")

    timeout = aiohttp.ClientTimeout(total=20)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(
            DISCORD_USER_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        ) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Discord identity verification failed with HTTP {response.status}."
                )

            user_data = await response.json()

    discord_id = user_data.get("id")

    if not isinstance(discord_id, str) or not discord_id.isdigit():
        raise RuntimeError("Discord returned an invalid account ID.")

    return user_data
