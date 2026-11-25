import base64
import json
import time
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.exceptions import InvalidSignature


KICK_PUBLIC_KEY_URL = "https://api.kick.com/public/v1/public-key"
PUBLIC_KEY_CACHE_SECONDS = 3600

_cached_public_key = None
_cached_public_key_at = 0


async def _fetch_public_key():
    global _cached_public_key, _cached_public_key_at

    if (
        _cached_public_key is not None
        and time.time() - _cached_public_key_at < PUBLIC_KEY_CACHE_SECONDS
    ):
        return _cached_public_key

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(KICK_PUBLIC_KEY_URL)
        response.raise_for_status()

    content = response.text.strip()

    if content.startswith("-----BEGIN PUBLIC KEY-----"):
        pem = content.encode("utf-8")
    else:
        data = response.json()

        def find_key(value: Any):
            if isinstance(value, dict):
                for key in ("public_key", "publicKey", "key"):
                    candidate = value.get(key)
                    if isinstance(candidate, str) and "BEGIN PUBLIC KEY" in candidate:
                        return candidate

                for nested in value.values():
                    result = find_key(nested)
                    if result:
                        return result

            elif isinstance(value, list):
                for nested in value:
                    result = find_key(nested)
                    if result:
                        return result

            return None

        key_text = find_key(data)

        if not key_text:
            raise ValueError("Kick public key was not found in the API response.")

        pem = key_text.encode("utf-8")

    public_key = serialization.load_pem_public_key(pem)

    _cached_public_key = public_key
    _cached_public_key_at = time.time()

    return public_key


async def verify_kick_webhook(
    raw_body: bytes,
    message_id: str | None,
    timestamp: str | None,
    signature: str | None,
) -> bool:
    if not message_id or not timestamp or not signature:
        return False

    try:
        public_key = await _fetch_public_key()
        decoded_signature = base64.b64decode(signature, validate=True)

        signed_payload = (
            message_id.encode("utf-8")
            + b"."
            + timestamp.encode("utf-8")
            + b"."
            + raw_body
        )

        public_key.verify(
            decoded_signature,
            signed_payload,
            padding.PKCS1v15(),
            hashes.SHA256(),
        )

        return True

    except (InvalidSignature, ValueError, TypeError):
        return False
    except Exception:
        return False
