
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.database.dependencies import get_db
from backend.app.api.platform_auth_dependencies import (
    get_current_platform_account,
)
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.streamer import Streamer
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.dashboard_session import DashboardSession
from backend.app.models.audit_log import AuditLog
from backend.app.services.password_service import hash_password
from backend.app.services.audit_service import record_audit_log


router = APIRouter(
    prefix="/platform/streamers",
    tags=["Platform Owner - Streamer Management"],
)


class CreateStreamerRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(min_length=2, max_length=100)

    owner_username: str = Field(min_length=1, max_length=100)
    owner_password: str = Field(min_length=12, max_length=256)

    kick_channel_id: Optional[str] = Field(default=None, max_length=64)
    discord_guild_id: Optional[str] = Field(default=None, max_length=32)


class StreamerStatusRequest(BaseModel):
    is_active: bool


def _serialize_streamer(streamer: Streamer):
    return {
        "id": streamer.id,
        "name": streamer.name,
        "slug": streamer.slug,
        "kick_channel_id": streamer.kick_channel_id,
        "discord_guild_id": streamer.discord_guild_id,
        "is_active": streamer.is_active,
        "created_at": streamer.created_at,
        "updated_at": streamer.updated_at,
    }


@router.post("")
def create_streamer(
    payload: CreateStreamerRequest,
    platform_account: PlatformAccount = Depends(
        get_current_platform_account
    ),
    db: Session = Depends(get_db),
):
    name = payload.name.strip()
    slug = payload.slug.strip().lower()
    owner_username = payload.owner_username.strip().lower()

    if not name:
        raise HTTPException(400, "Streamer name cannot be empty.")

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
        raise HTTPException(
            400,
            "Slug must contain only lowercase letters, numbers, and hyphens.",
        )

    if not owner_username or any(c.isspace() for c in owner_username):
        raise HTTPException(
            400,
            "Owner username cannot be empty or contain spaces.",
        )

    existing = db.query(Streamer).filter(
        Streamer.slug == slug
    ).first()

    if existing:
        raise HTTPException(409, "This streamer slug is already in use.")

    streamer = Streamer(
        name=name,
        slug=slug,
        kick_channel_id=payload.kick_channel_id,
        discord_guild_id=payload.discord_guild_id,
        is_active=True,
    )

    try:
        db.add(streamer)
        db.flush()

        owner = DashboardAccount(
            streamer_id=streamer.id,
            username=owner_username,
            password_hash=hash_password(payload.owner_password),
            role="owner",
            is_active=True,
        )

        db.add(owner)
        db.flush()

        record_audit_log(
            db=db,
            streamer_id=streamer.id,
            action="platform_streamer_created",
            actor_platform_account_id=platform_account.id,
            actor_role="platform_owner",
            target_type="streamer",
            target_id=streamer.id,
            after_data={
                "name": streamer.name,
                "slug": streamer.slug,
                "owner_username": owner.username,
                "is_active": streamer.is_active,
            },
            source="platform",
        )

        db.commit()
        db.refresh(streamer)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "The streamer slug, Kick channel ID, Discord server ID, or Owner username conflicts with an existing record.",
        )
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "message": "Streamer and Owner account created successfully.",
        "streamer": _serialize_streamer(streamer),
        "owner": {
            "id": owner.id,
            "username": owner.username,
            "role": owner.role,
            "is_active": owner.is_active,
        },
    }


@router.get("")
def list_streamers(
    platform_account: PlatformAccount = Depends(
        get_current_platform_account
    ),
    db: Session = Depends(get_db),
):
    streamers = (
        db.query(Streamer)
        .order_by(Streamer.id.asc())
        .all()
    )

    return {
        "success": True,
        "total": len(streamers),
        "streamers": [
            _serialize_streamer(streamer)
            for streamer in streamers
        ],
    }


@router.get("/{streamer_id}")
def get_streamer(
    streamer_id: int,
    platform_account: PlatformAccount = Depends(
        get_current_platform_account
    ),
    db: Session = Depends(get_db),
):
    streamer = db.query(Streamer).filter(
        Streamer.id == streamer_id
    ).first()

    if streamer is None:
        raise HTTPException(404, "Streamer not found.")

    dashboard_accounts = (
        db.query(DashboardAccount)
        .filter(DashboardAccount.streamer_id == streamer.id)
        .order_by(DashboardAccount.id.asc())
        .all()
    )

    return {
        "success": True,
        "streamer": _serialize_streamer(streamer),
        "dashboard_accounts": [
            {
                "id": account.id,
                "username": account.username,
                "role": account.role,
                "is_active": account.is_active,
                "created_at": account.created_at,
            }
            for account in dashboard_accounts
        ],
    }


@router.patch("/{streamer_id}/status")
def update_streamer_status(
    streamer_id: int,
    payload: StreamerStatusRequest,
    platform_account: PlatformAccount = Depends(
        get_current_platform_account
    ),
    db: Session = Depends(get_db),
):
    streamer = db.query(Streamer).filter(
        Streamer.id == streamer_id
    ).with_for_update().first()

    if streamer is None:
        raise HTTPException(404, "Streamer not found.")

    if payload.is_active:
        from backend.app.services.service_policy import expiration_enforced
        if expiration_enforced(db, streamer_id):
            raise HTTPException(409, "Renew the service expiration or disable automatic suspension before reactivating.")

    previous_status = streamer.is_active
    new_status = payload.is_active

    if previous_status == new_status:
        return {
            "success": True,
            "message": "Streamer service status is unchanged.",
            "streamer_id": streamer.id,
            "is_active": streamer.is_active,
        }

    now = datetime.now(timezone.utc)

    streamer.is_active = new_status

    revoked_sessions = 0

    if not new_status:
        sessions = (
            db.query(DashboardSession)
            .filter(
                DashboardSession.streamer_id == streamer.id,
                DashboardSession.revoked_at.is_(None),
            )
            .all()
        )

        for session in sessions:
            session.revoked_at = now
            revoked_sessions += 1

    record_audit_log(
        db=db,
        streamer_id=streamer.id,
        action=(
            "platform_streamer_activated"
            if new_status
            else "platform_streamer_suspended"
        ),
        actor_platform_account_id=platform_account.id,
        actor_role="platform_owner",
        target_type="streamer",
        target_id=streamer.id,
        before_data={"is_active": previous_status},
        after_data={"is_active": new_status},
        source="platform",
    )

    try:
        db.commit()
        db.refresh(streamer)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "message": (
            "Streamer service activated."
            if new_status
            else "Streamer service suspended."
        ),
        "streamer_id": streamer.id,
        "is_active": streamer.is_active,
        "revoked_dashboard_sessions": revoked_sessions,
    }


@router.get("/{streamer_id}/audit-logs")
def get_streamer_audit_logs(
    streamer_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    platform_account: PlatformAccount = Depends(
        get_current_platform_account
    ),
    db: Session = Depends(get_db),
):
    streamer = db.query(Streamer).filter(
        Streamer.id == streamer_id
    ).first()

    if streamer is None:
        raise HTTPException(404, "Streamer not found.")

    logs = (
        db.query(AuditLog)
        .filter(
            AuditLog.streamer_id == streamer_id,
            AuditLog.actor_platform_account_id.isnot(None),
        )
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "streamer_id": streamer_id,
        "total": len(logs),
        "audit_logs": [
            {
                "id": log.id,
                "actor_platform_account_id": log.actor_platform_account_id,
                "actor_role": log.actor_role,
                "action": log.action,
                "target_type": log.target_type,
                "target_id": log.target_id,
                "before_data": log.before_data,
                "after_data": log.after_data,
                "source": log.source,
                "created_at": log.created_at,
            }
            for log in logs
        ],
    }


@router.post("/{streamer_id}/community/export")
def export_registered_community(streamer_id: int, platform_account: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    from fastapi.responses import Response
    from backend.app.services.platform_community_export import export_registered_members
    if db.query(Streamer).filter(Streamer.id == streamer_id).first() is None:
        raise HTTPException(404, "Streamer not found")
    try:
        content = export_registered_members(db, streamer_id, platform_account)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(413, str(exc)) from exc
    return Response(content=content, media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="kcms-community.csv"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


class DeleteStreamerRequest(BaseModel):
    confirmation: str = Field(min_length=2, max_length=100)
    password: SecretStr
    counts: dict[str, int] = Field(max_length=100)


@router.get("/{streamer_id}/deletion-preview")
def deletion_preview(
    streamer_id: int,
    platform_account: PlatformAccount = Depends(get_current_platform_account),
    db: Session = Depends(get_db),
):
    from backend.app.services.streamer_deletion import DeletionBlocked, preview_streamer_deletion
    try:
        result = preview_streamer_deletion(db.connection(), streamer_id)
        if result is None:
            raise HTTPException(404, "Streamer not found.")
        return result
    except DeletionBlocked as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/{streamer_id}/delete")
def permanently_delete_streamer(
    streamer_id: int,
    payload: DeleteStreamerRequest,
    platform_account: PlatformAccount = Depends(get_current_platform_account),
    db: Session = Depends(get_db),
):
    from sqlalchemy.exc import SQLAlchemyError
    from backend.app.api.owner_database import reauthenticate
    from backend.app.services.streamer_deletion import DeletionBlocked, delete_streamer_data
    from backend.app.services.live_chat_store import forget_streamer
    from types import SimpleNamespace
    password = payload.password.get_secret_value()
    if not 1 <= len(password) <= 256:
        raise HTTPException(403, "Owner verification failed.")
    reauthenticate(db, platform_account, SimpleNamespace(password=password))
    try:
        counts = delete_streamer_data(
            db.connection(), streamer_id, payload.confirmation, payload.counts
        )
        record_audit_log(
            db, streamer_id=None, action="platform_streamer_deleted",
            actor_role="platform_owner", actor_platform_account_id=platform_account.id,
            target_type="streamer", target_id=streamer_id,
            after_data={"deleted_counts": counts}, source="platform",
        )
        db.commit()
    except DeletionBlocked as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(409, "Deletion could not be completed. No changes committed.") from None
    forget_streamer(streamer_id)
    return {"deleted": True, "streamer_id": streamer_id, "counts": counts}
