
from datetime import datetime, timedelta, timezone

import aiohttp

from backend.app.core.config import get_settings


KICK_TOKEN_URL = "https://id.kick.com/oauth/token"


async def exchange_authorization_code(
    authorization_code: str,
    code_verifier: str,
    redirect_uri: str | None = None,
) -> dict:
    """Exchange a Kick authorization code for OAuth tokens."""

    settings = get_settings()

    if not settings.KICK_CLIENT_ID:
        raise RuntimeError("KICK_CLIENT_ID is not configured.")

    if not settings.KICK_CLIENT_SECRET:
        raise RuntimeError("KICK_CLIENT_SECRET is not configured.")

    if not settings.KICK_REDIRECT_URI:
        raise RuntimeError("KICK_REDIRECT_URI is not configured.")

    if not authorization_code or not code_verifier:
        raise ValueError(
            "Authorization code and PKCE verifier are required."
        )

    payload = {
        "grant_type": "authorization_code",
        "client_id": settings.KICK_CLIENT_ID,
        "client_secret": (
            settings.KICK_CLIENT_SECRET.get_secret_value()
        ),
        "redirect_uri": redirect_uri or settings.KICK_REDIRECT_URI,
        "code": authorization_code,
        "code_verifier": code_verifier,
    }

    timeout = aiohttp.ClientTimeout(total=20)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.post(
                KICK_TOKEN_URL,
                data=payload,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded"
                },
            ) as response:

                if response.status != 200:
                    raise RuntimeError(
                        f"Kick token exchange failed with HTTP "
                        f"{response.status}."
                    )

                token_data = await response.json(
                    content_type=None
                )

        except aiohttp.ClientError as exc:
            raise RuntimeError(
                "Could not communicate with Kick's OAuth server."
            ) from exc

    access_token = token_data.get("access_token")
    refresh_token = token_data.get("refresh_token")
    expires_in = token_data.get("expires_in")
    token_type = token_data.get("token_type")
    scope = token_data.get("scope", "")

    if not isinstance(access_token, str) or not access_token:
        raise RuntimeError(
            "Kick returned an invalid access token response."
        )

    if not isinstance(refresh_token, str) or not refresh_token:
        raise RuntimeError(
            "Kick returned an invalid refresh token response."
        )

    if (
        isinstance(expires_in, bool)
        or not isinstance(expires_in, (int, float))
        or expires_in <= 0
    ):
        raise RuntimeError(
            "Kick returned an invalid token expiry."
        )

    if not isinstance(scope, str):
        raise RuntimeError(
            "Kick returned an invalid scope response."
        )

    if not isinstance(token_type, str) or not token_type:
        raise RuntimeError(
            "Kick returned an invalid token type."
        )

    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=expires_in
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": token_type,
        "expires_in": expires_in,
        "expires_at": expires_at,
        "scopes": scope.split(),
    }



async def get_authenticated_kick_account(access_token: str) -> dict:
    """Retrieve the identity and channel slug of the authorized Kick account."""

    if not access_token:
        raise ValueError("Kick access token is required.")

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
    }

    timeout = aiohttp.ClientTimeout(total=20)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        try:
            async with session.get(
                "https://api.kick.com/public/v1/users",
                headers=headers,
            ) as response:
                if response.status != 200:
                    raise RuntimeError(
                        f"Kick user lookup failed with HTTP {response.status}."
                    )

                user_data = await response.json()

            async with session.get(
                "https://api.kick.com/public/v1/channels",
                headers=headers,
            ) as response:
                if response.status != 200:
                    raise RuntimeError(
                        f"Kick channel lookup failed with HTTP {response.status}."
                    )

                channel_data = await response.json()

        except aiohttp.ClientError as exc:
            raise RuntimeError(
                "Could not retrieve the authenticated Kick account."
            ) from exc

    users = user_data.get("data")
    channels = channel_data.get("data")

    if not isinstance(users, list) or not users:
        raise RuntimeError("Kick did not return an authenticated user.")

    if not isinstance(channels, list) or not channels:
        raise RuntimeError("Kick did not return an authenticated channel.")

    user = users[0]
    channel = channels[0]

    user_id = user.get("user_id")
    username = channel.get("slug")

    if user_id is None or not username:
        raise RuntimeError("Kick returned incomplete account information.")

    broadcaster_user_id = channel.get("broadcaster_user_id")

    if (
        broadcaster_user_id is not None
        and str(broadcaster_user_id) != str(user_id)
    ):
        raise RuntimeError(
            "Kick user and channel identities do not match."
        )

    return {
        "kick_user_id": str(user_id),
        "kick_username": username,
        "display_name": user.get("name"),
    }
