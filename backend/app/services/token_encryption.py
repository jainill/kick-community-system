
from cryptography.fernet import Fernet, InvalidToken

from backend.app.core.config import get_settings


def get_fernet() -> Fernet:
    """Create a Fernet encryption instance using the configured secret key."""
    settings = get_settings()
    key = settings.get_kick_token_encryption_key()

    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "KICK_TOKEN_ENCRYPTION_KEY is invalid. "
            "Generate a valid Fernet key."
        ) from exc


def encrypt_token(token: str) -> str:
    """Encrypt an OAuth token before database storage."""
    if not token:
        raise ValueError("Cannot encrypt an empty token.")

    encrypted = get_fernet().encrypt(token.encode("utf-8"))
    return encrypted.decode("utf-8")


def decrypt_token(encrypted_token: str) -> str:
    """Decrypt a stored OAuth token."""
    if not encrypted_token:
        raise ValueError("Cannot decrypt an empty token.")

    try:
        decrypted = get_fernet().decrypt(
            encrypted_token.encode("utf-8")
        )
        return decrypted.decode("utf-8")
    except (InvalidToken, ValueError, UnicodeDecodeError) as exc:
        raise RuntimeError(
            "Token decryption failed. The token or encryption key may be invalid."
        ) from exc
