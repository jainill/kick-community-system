"""Kick developer Events API: scoped chat webhook registration and cleanup."""
import time

import httpx

URL = "https://api.kick.com/public/v1/events/subscriptions"
USERS_URL = "https://api.kick.com/public/v1/users"
EVENT = "chat.message.sent"
VERSION = 1
# Protect against immediate repeated POST after an ambiguous result or delayed listing.
# The API has no documented idempotency key. This is deliberately process-local.
_recent_create: dict[tuple[str, int], float] = {}
CREATE_COOLDOWN = 120


class SubscriptionError(RuntimeError):
    """Safe, bounded error; never include a provider body, token or subscription ID."""


def result(state, message, count=None):
    return {"state": state, "message": message, "count": count}


def channel_number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise SubscriptionError("Invalid connected broadcaster identity.")
    raw = str(value)
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 19:
        raise SubscriptionError("Invalid connected broadcaster identity.")
    number = int(raw)
    if not 0 < number <= 2**63 - 1 or str(number) != raw:
        raise SubscriptionError("Invalid connected broadcaster identity.")
    return number


def matching_ids(rows, app_id, channel):
    if not isinstance(rows, list):
        raise SubscriptionError("Kick returned an invalid subscription list.")
    matches = set()
    foreign_candidate = False
    seen = {}
    for row in rows:
        if not isinstance(row, dict):
            raise SubscriptionError("Kick returned an invalid subscription entry.")
        # Validate the documented identifying fields before trusting a list as empty.
        rid = row.get("id")
        app = row.get("app_id")
        broadcaster = row.get("broadcaster_user_id")
        event = row.get("event")
        method = row.get("method")
        version = row.get("version")
        if (not isinstance(rid, str) or not rid or len(rid) > 128
                or not isinstance(app, str) or not app
                or type(broadcaster) is not int or broadcaster <= 0
                or not isinstance(event, str) or not event
                or not isinstance(method, str) or not method
                or type(version) is not int or version <= 0):
            raise SubscriptionError("Kick returned incomplete subscription metadata.")
        identity = (app, broadcaster, event, method, version)
        if rid in seen and seen[rid] != identity:
            raise SubscriptionError("Kick returned conflicting subscription metadata.")
        seen[rid] = identity
        if identity == (app_id, channel, EVENT, "webhook", VERSION):
            matches.add(rid)
        elif identity[1:] == (channel, EVENT, "webhook", VERSION):
            foreign_candidate = True
    if foreign_candidate and not matches:
        raise SubscriptionError("Kick lists a matching event under another app identity. No changes made.")
    return sorted(matches)


class KickSubscriptions:
    def __init__(self, client, token, app_id, channel):
        if not token or not app_id:
            raise SubscriptionError("Kick credentials are unavailable.")
        self.client = client
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        self.app_id = app_id
        self.channel = channel_number(channel)

    async def request(self, method, url=URL, expected=200, **kwargs):
        try:
            response = await self.client.request(method, url, headers=self.headers, **kwargs)
        except (httpx.HTTPError, TimeoutError):
            raise SubscriptionError("Kick could not be reached. Check status before retrying.") from None
        if response.status_code != expected:
            raise SubscriptionError(f"Kick subscription request failed (HTTP {response.status_code}).")
        if expected == 204:
            return None
        try:
            body = response.json()
        except ValueError:
            raise SubscriptionError("Kick returned an invalid JSON response.") from None
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise SubscriptionError("Kick returned an invalid response.")
        return body["data"]

    async def verify_identity(self):
        # Kick derives the POST broadcaster from the USER token, not the body.
        users = await self.request("GET", USERS_URL)
        if (len(users) != 1 or not isinstance(users[0], dict)
                or type(users[0].get("user_id")) is not int
                or users[0]["user_id"] != self.channel):
            raise SubscriptionError("Kick token identity does not match this streamer.")

    async def list_ids(self):
        rows = await self.request("GET", params={"broadcaster_user_id": self.channel})
        return matching_ids(rows, self.app_id, self.channel)

    async def delete_ids(self, ids):
        if ids:
            await self.request("DELETE", expected=204, params=[("id", rid) for rid in ids])

    async def status(self):
        ids = await self.list_ids()
        if not ids and _recent_create.get((self.app_id, self.channel), 0) > time.monotonic():
            return result("unknown", "Recent registration is not yet visible. Wait two minutes, then check status.", None)
        return self.describe(ids)

    @staticmethod
    def describe(ids):
        if not ids:
            return result("missing", "No chat webhook subscription found.", 0)
        if len(ids) > 1:
            return result("duplicate", "Multiple chat subscriptions found. Repair to keep one.", len(ids))
        return result("subscribed", "Chat subscription verified at Kick. Live delivery still needs testing.", 1)

    async def ensure(self):
        await self.verify_identity()
        ids = await self.list_ids()
        if len(ids) == 1:
            return self.describe(ids)
        if len(ids) > 1:
            # Preserve one existing subscription; never delete a different event/app/channel.
            await self.delete_ids(ids[1:])
            return self.describe(await self.list_ids())
        key = (self.app_id, self.channel)
        now = time.monotonic()
        for old in list(_recent_create):
            if _recent_create[old] <= now:
                del _recent_create[old]
        if key in _recent_create:
            return result("unknown", "Recent registration is not yet visible. Wait two minutes, then check status.", None)
        _recent_create[key] = now + CREATE_COOLDOWN
        data = await self.request("POST", json={
            "events": [{"name": EVENT, "version": VERSION}], "method": "webhook",
        })
        if (len(data) != 1 or not isinstance(data[0], dict)
                or data[0].get("name") != EVENT
                or type(data[0].get("version")) is not int
                or data[0]["version"] != VERSION
                or data[0].get("error")
                or not isinstance(data[0].get("subscription_id"), str)
                or not data[0]["subscription_id"]):
            raise SubscriptionError("Kick did not confirm chat subscription creation. Check status before retrying.")
        # A successful POST alone is not proof, e.g. delayed provider visibility.
        ids = await self.list_ids()
        if not ids or data[0]["subscription_id"] not in ids:
            return result("unknown", "Kick accepted registration but it is not yet verified. Check status later.", None)
        _recent_create.pop(key, None)
        return self.describe(ids)

    async def cleanup(self):
        await self.verify_identity()
        ids = await self.list_ids()
        if not ids and _recent_create.get((self.app_id, self.channel), 0) > time.monotonic():
            raise SubscriptionError("Recent registration is not yet visible; cleanup cannot be verified.")
        await self.delete_ids(ids)
        remaining = await self.list_ids() if ids else []
        if remaining:
            raise SubscriptionError("Kick still lists chat subscriptions after cleanup.")
        return result("removed", "Chat subscriptions absent at Kick.", 0)


async def manage_subscription(credentials, app_id, channel, operation):
    if not credentials:
        return result("disconnected", "Connect Kick first.", None)
    if ("events:subscribe" not in credentials.get("scopes", [])
            or channel_number(credentials.get("kick_user_id")) != channel_number(channel)):
        raise SubscriptionError("Kick permissions or broadcaster identity do not match. Check the connection.")
    async with httpx.AsyncClient(timeout=8, follow_redirects=False, trust_env=False) as client:
        service = KickSubscriptions(client, credentials.get("access_token"), app_id, channel)
        if operation == "status":
            return await service.status()
        if operation == "repair":
            return await service.ensure()
        if operation == "cleanup":
            return await service.cleanup()
        raise ValueError("Unknown subscription operation.")
