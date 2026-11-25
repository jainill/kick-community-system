
import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from sqlalchemy.orm import Session

from backend.app.models.kick_oauth_state import KickOAuthState
from backend.app.services.token_encryption import encrypt_token, decrypt_token


KICK_AUTHORIZE_URL = "https://id.kick.com/oauth/authorize"
OAUTH_STATE_LIFETIME_MINUTES = 10


def generate_pkce_pair() -> tuple[str, str]:
    """Generate a PKCE verifier and its S256 challenge."""

    verifier = secrets.token_urlsafe(64)

    challenge_digest = hashlib.sha256(
        verifier.encode("ascii")
    ).digest()

    challenge = base64.urlsafe_b64encode(
        challenge_digest
    ).rstrip(b"=").decode("ascii")

    return verifier, challenge


def create_authorization_request(
    db: Session,
    streamer_id: int,
    client_id: str,
    redirect_uri: str,
    scopes: list[str],
) -> dict:
    """Create and persist a secure Kick OAuth authorization request."""

    if not client_id or not redirect_uri:
        raise ValueError("Kick client ID and redirect URI are required.")

    if not scopes or not all(
        isinstance(scope, str) and scope.strip()
        for scope in scopes
    ):
        raise ValueError("At least one valid Kick OAuth scope is required.")

    state = secrets.token_urlsafe(32)
    state_hash = hashlib.sha256(
        state.encode("utf-8")
    ).hexdigest()

    verifier, challenge = generate_pkce_pair()

    expires_at = datetime.now(timezone.utc) + timedelta(
        minutes=OAUTH_STATE_LIFETIME_MINUTES
    )

    oauth_state = KickOAuthState(
        streamer_id=streamer_id,
        state_hash=state_hash,
        code_verifier_encrypted=encrypt_token(verifier),
        expires_at=expires_at,
    )

    try:
        db.add(oauth_state)
        db.commit()
    except Exception:
        db.rollback()
        raise

    parameters = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }

    authorization_url = (
        f"{KICK_AUTHORIZE_URL}?{urlencode(parameters)}"
    )

    return {
        "authorization_url": authorization_url,
        "expires_at": expires_at,
    }


def consume_authorization_state(
    db: Session,
    streamer_id: int,
    state: str,
) -> str:
    """Validate a callback state and return its one-time PKCE verifier."""

    if not state:
        raise ValueError("OAuth state is required.")

    state_hash = hashlib.sha256(
        state.encode("utf-8")
    ).hexdigest()

    oauth_state = (
        db.query(KickOAuthState)
        .filter(
            KickOAuthState.state_hash == state_hash,
            KickOAuthState.streamer_id == streamer_id,
        )
        .with_for_update()
        .first()
    )

    if oauth_state is None:
        raise ValueError("Invalid or already-used OAuth state.")

    if oauth_state.expires_at <= datetime.now(timezone.utc):
        try:
            db.delete(oauth_state)
            db.commit()
        except Exception:
            db.rollback()
            raise

        raise ValueError("OAuth authorization request has expired.")

    try:
        verifier = decrypt_token(
            oauth_state.code_verifier_encrypted
        )

        # State is single-use. Delete it after successful validation.
        db.delete(oauth_state)
        db.commit()

        return verifier

    except Exception:
        db.rollback()
        raise
