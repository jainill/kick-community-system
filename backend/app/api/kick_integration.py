"""Authenticated, tenant-isolated Kick OAuth connection endpoints.

OAuth callback requires the same signed-in streamer owner and a one-time PKCE
state associated with that streamer's account. Never expose tokens to the UI.
"""
import asyncio
import hashlib
import logging
from datetime import datetime, timezone
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.auth_dependencies import require_owner, require_roles
from backend.app.core.config import get_settings
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.kick_oauth_state import KickOAuthState
from backend.app.models.kick_connection import KickConnection
from backend.app.models.streamer import Streamer
from backend.app.services.audit_service import record_audit_log
from backend.app.services.kick_oauth_service import (
    create_authorization_request, consume_authorization_state,
)
from backend.app.services.kick_api_service import (
    exchange_authorization_code, get_authenticated_kick_account,
)
from backend.app.services.kick_connection_service import disconnect_kick_connection, save_kick_connection

from backend.app.services.kick_token_service import get_valid_kick_credentials
from backend.app.services.kick_subscription_service import (
    manage_subscription, result, SubscriptionError,
)

logger = logging.getLogger(__name__)
_subscription_locks: dict[int, asyncio.Lock] = {}


def subscription_lock(streamer_id):
    return _subscription_locks.setdefault(streamer_id, asyncio.Lock())


async def subscription_operation(db, streamer_id, operation):
    """Caller holds the tenant's process lock. No remote IDs come from clients."""
    try:
        credentials = await get_valid_kick_credentials(db, streamer_id)
        # Refresh can commit; reload after it and confirm the current tenant mapping.
        streamer = db.query(Streamer).filter(
            Streamer.id == streamer_id, Streamer.is_active.is_(True),
        ).populate_existing().first()
        connection = db.query(KickConnection).filter(
            KickConnection.streamer_id == streamer_id,
            KickConnection.is_connected.is_(True),
        ).populate_existing().first()
        if streamer is None or connection is None or credentials is None:
            return result("disconnected", "No active Kick connection.", None)
        if (credentials["streamer_id"] != streamer_id
                or connection.kick_user_id != credentials["kick_user_id"]
                or streamer.kick_channel_id != connection.kick_user_id):
            raise SubscriptionError("Kick channel mapping does not match this streamer.")
        return await manage_subscription(
            credentials, get_settings().KICK_CLIENT_ID, streamer.kick_channel_id, operation,
        )
    except SubscriptionError as exc:
        return result("unknown", str(exc), None)
    except Exception:
        db.rollback()
        logger.warning("Kick subscription operation unavailable for streamer %s", streamer_id)
        return result("unknown", "Kick subscription could not be verified. Check connection and retry status.", None)


def audit_subscription(db, account, operation, outcome):
    record_audit_log(
        db, streamer_id=account.streamer_id, action="kick_webhook_" + operation,
        actor_role=account.role, target_type="kick_connection",
        after_data={"state": outcome["state"], "count": outcome["count"]},
        source="dashboard",
    )
    db.commit()


router = APIRouter(prefix="/kick/integration", tags=["Kick Integration"])
SCOPES = ["user:read", "channel:read", "chat:write", "events:subscribe"]


def _check_configuration():
    settings = get_settings()
    if not settings.KICK_CLIENT_ID or not settings.KICK_CLIENT_SECRET or not settings.KICK_REDIRECT_URI:
        raise HTTPException(503, "Kick developer credentials are not fully configured in the server environment.")
    if not settings.KICK_TOKEN_ENCRYPTION_KEY:
        raise HTTPException(503, "Kick token encryption is not configured.")
    uri = urlsplit(settings.KICK_REDIRECT_URI)
    if uri.scheme not in ("http", "https") or not uri.netloc or uri.path not in ("/kick/integration/callback", "/api/kick/integration/callback"):
        raise HTTPException(503, "KICK_REDIRECT_URI must end with /kick/integration/callback.")
    if uri.scheme == "http" and uri.hostname not in ("localhost", "127.0.0.1"):
        raise HTTPException(503, "Kick OAuth callback must use HTTPS except on localhost.")
    return settings


@router.get("/status")
def integration_status(
    account: DashboardAccount = Depends(require_roles("owner", "admin", "moderator")),
    db: Session = Depends(get_db),
):
    connection = db.query(KickConnection).filter(
        KickConnection.streamer_id == account.streamer_id,
        KickConnection.is_connected.is_(True),
    ).first()
    settings = get_settings()
    return {
        "success": True,
        "connected": connection is not None,
        "kick_username": connection.kick_username if connection else None,
        "kick_user_id": connection.kick_user_id if connection else None,
        "scopes": connection.scopes.split() if connection and connection.scopes else [],
        "can_manage": account.role == "owner",
        "configured": bool(settings.KICK_CLIENT_ID and settings.KICK_CLIENT_SECRET
                           and settings.KICK_REDIRECT_URI and settings.KICK_TOKEN_ENCRYPTION_KEY),
    }


@router.post("/authorize")
def authorize(
    account: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    settings = _check_configuration()
    data = create_authorization_request(
        db, account.streamer_id, settings.KICK_CLIENT_ID,
        settings.KICK_REDIRECT_URI, SCOPES,
    )
    return {"success": True, "authorization_url": data["authorization_url"]}


@router.get("/callback")
async def callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    account: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    _check_configuration()
    if error:
        raise HTTPException(400, "Kick authorization was denied or cancelled.")
    if not code or not state or len(state) > 256 or len(code) > 4096:
        raise HTTPException(400, "Kick authorization callback is missing valid code/state parameters.")
    digest = hashlib.sha256(state.encode("utf-8")).hexdigest()
    pending = db.query(KickOAuthState).filter(KickOAuthState.state_hash == digest).first()
    if pending is None or pending.streamer_id != account.streamer_id:
        raise HTTPException(403, "Kick authorization state does not belong to this streamer owner.")
    try:
        verifier = consume_authorization_state(db, account.streamer_id, state)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    # Exchange happens only after one-time state validation; failure requires reauthorization.
    try:
        tokens = await exchange_authorization_code(code, verifier)
        required_scopes = set(SCOPES)
        granted_scopes = set(tokens["scopes"])
        if not required_scopes.issubset(granted_scopes):
            missing_scopes = sorted(required_scopes - granted_scopes)
            raise ValueError(
                f"Missing Kick permissions: {', '.join(missing_scopes)}. "
                "Please reconnect and approve every requested scope."
            )
        identity = await get_authenticated_kick_account(tokens["access_token"])
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(502, str(exc)) from exc
    required_scopes = set(SCOPES)
    granted_scopes = set(tokens["scopes"])
    if not required_scopes.issubset(granted_scopes):
        raise HTTPException(400, "Kick did not grant the required permissions. Retry and approve all scopes.")
    async with subscription_lock(account.streamer_id):
        streamer = db.query(Streamer).filter(
            Streamer.id == account.streamer_id,
            Streamer.is_active.is_(True),
        ).with_for_update().first()
        if streamer is None:
            raise HTTPException(403, "Streamer service is inactive.")
        new_channel_id = str(identity["kick_user_id"])
        conflict = db.query(Streamer).filter(
            Streamer.id != streamer.id, Streamer.kick_channel_id == new_channel_id
        ).first()
        if conflict is not None:
            db.rollback()
            raise HTTPException(409, "This Kick channel is already linked to another streamer.")
        existing_connection = db.query(KickConnection).filter(
            KickConnection.kick_user_id == new_channel_id,
            KickConnection.streamer_id != streamer.id,
            KickConnection.is_connected.is_(True),
        ).first()
        if existing_connection is not None:
            db.rollback()
            raise HTTPException(409, "This Kick account is already connected to another streamer.")
        previous = streamer.kick_channel_id
        try:
            # Important: the channel ID used by webhook routing is the broadcaster user ID.
            streamer.kick_channel_id = new_channel_id
            db.flush()
            save_kick_connection(
                db, streamer_id=streamer.id,
                kick_user_id=new_channel_id,
                kick_username=identity["kick_username"],
                access_token=tokens["access_token"],
                refresh_token=tokens["refresh_token"],
                token_expires_at=tokens["expires_at"],
                scopes=tokens["scopes"],
            )
            record_audit_log(
                db, streamer_id=streamer.id, action="kick_account_connected",
                actor_role=account.role, target_type="kick_connection",
                after_data={"kick_username": identity["kick_username"],
                            "channel_id": new_channel_id, "previous_channel_id": previous},
                source="dashboard",
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, "Kick channel is already assigned to another streamer.") from exc
        except Exception:
            db.rollback()
            raise
        # OAuth is already durable. Subscription failure must not undo the connection.
        outcome = await subscription_operation(db, account.streamer_id, "repair")
        try:
            audit_subscription(db, account, "auto_register", outcome)
        except Exception:
            db.rollback()
            logger.warning("Could not audit Kick registration for streamer %s", account.streamer_id)
    return RedirectResponse(url=f"{get_settings().dashboard_url()}/streamer/settings/kick", status_code=303)


@router.get("/webhook-status")
async def webhook_status(
    account: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    async with subscription_lock(account.streamer_id):
        return await subscription_operation(db, account.streamer_id, "status")


@router.post("/webhook-repair")
async def webhook_repair(
    account: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    async with subscription_lock(account.streamer_id):
        outcome = await subscription_operation(db, account.streamer_id, "repair")
        audit_subscription(db, account, "repair", outcome)
        return outcome


@router.post("/disconnect")
async def disconnect(
    account: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    async with subscription_lock(account.streamer_id):
        # Remote cleanup uses the still-available broadcaster credentials.
        outcome = await subscription_operation(db, account.streamer_id, "cleanup")
        streamer = db.query(Streamer).filter(
            Streamer.id == account.streamer_id,
        ).populate_existing().with_for_update().first()
        if streamer is None:
            raise HTTPException(404, "Streamer not found.")
        old_id = streamer.kick_channel_id
        # Preserve local disconnect even if Kick is unreachable.
        streamer.kick_channel_id = None
        if not disconnect_kick_connection(db, account.streamer_id):
            db.rollback()
            return {"success": True, "message": "Kick is already disconnected."}
        record_audit_log(
            db, streamer_id=account.streamer_id, action="kick_account_disconnected",
            actor_role=account.role, target_type="kick_connection",
            after_data={"previous_channel_id": old_id, "webhook_cleanup": outcome["state"]},
            source="dashboard",
        )
        db.commit()
        warning = None
        if outcome["state"] != "removed":
            warning = "Kick disconnected locally; remote chat subscription cleanup was not verified."
        return {"success": True, "message": "Kick connection removed from this streamer.",
                "webhook_cleanup": outcome["state"], "warning": warning}
