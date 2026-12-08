from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Literal
from backend.app.api.auth_dependencies import get_current_dashboard_user, require_owner_or_admin
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.user import User
from backend.app.services.audit_service import record_audit_log
from backend.app.services.member_removal import remove_member, MemberRemovalError

from backend.app.database.dependencies import get_db
from backend.app.schemas.user import UserRegistration
from backend.app.services.user_service import register_user

router = APIRouter(
    prefix="/users",
    tags=["Users"]
)


@router.post("/register")
def create_user(
    registration: UserRegistration,
    discord_guild_id: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
):
    from backend.app.core.config import get_settings
    if get_settings().COMMUNITY_WEB_REGISTRATION_ENABLED:
        raise HTTPException(403, "Use the Discord registration button.")
    result = register_user(
        db,
        registration,
        discord_guild_id=discord_guild_id,
    )

    if not result["success"]:
        raise HTTPException(
            status_code=409,
            detail=result["message"],
        )

    return result

    if not result["success"]:
        raise HTTPException(
            status_code=409,
            detail=result["message"]
        )

    return result

class MemberUpdateRequest(BaseModel):
    kick_username: str | None = Field(default=None, min_length=1, max_length=100)
    rainbet_username: str | None = Field(default=None, min_length=1, max_length=100)
    status: Literal["approved", "review"] | None = None


@router.get("")
def list_members(
    status: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    account: DashboardAccount = Depends(get_current_dashboard_user),
    db: Session = Depends(get_db),
):
    query = db.query(User).filter(
        User.streamer_id == account.streamer_id, User.status != "deleted"
    )

    if status:
        if status not in ["approved", "review"]:
            raise HTTPException(
                status_code=400,
                detail="Status must be approved or review.",
            )
        query = query.filter(User.status == status)

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            User.discord_id.ilike(term)
            | User.kick_username.ilike(term)
            | User.rainbet_username.ilike(term)
        )

    total = query.count()

    members = (
        query.order_by(User.created_at.desc(), User.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "success": True,
        "total": total,
        "limit": limit,
        "offset": offset,
        "members": [
            {
                "id": member.id,
                "discord_id": member.discord_id,
                "kick_username": member.kick_username,
                "rainbet_username": member.rainbet_username,
                "status": member.status,
                "created_at": member.created_at,
            }
            for member in members
        ],
    }


@router.patch("/{user_id}")
def update_member(
    user_id: int,
    payload: MemberUpdateRequest,
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db),
):
    member = db.query(User).filter(
        User.id == user_id,
        User.streamer_id == account.streamer_id,
        User.status != "deleted",
    ).with_for_update().first()

    if member is None:
        raise HTTPException(
            status_code=404,
            detail="Member not found.",
        )

    changes = payload.model_dump(exclude_unset=True)

    if not changes:
        raise HTTPException(
            status_code=400,
            detail="No changes were provided.",
        )

    for field in ["kick_username", "rainbet_username"]:
        if field in changes:
            value = changes[field]

            if value is None or not value.strip():
                raise HTTPException(
                    status_code=400,
                    detail=f"{field} cannot be empty.",
                )

            changes[field] = value.strip()

    before_data = {
        "kick_username": member.kick_username,
        "rainbet_username": member.rainbet_username,
        "status": member.status,
    }

    for field in ["kick_username", "rainbet_username"]:
        value = changes.get(field, getattr(member, field))

        if not value:
            continue

        duplicate = db.query(User).filter(
            User.streamer_id == account.streamer_id,
            User.id != member.id,
            User.status != "deleted",
            getattr(User, field).ilike(value),
        ).first()

        if duplicate:
            changes["status"] = "review"
    for field, value in changes.items():
        setattr(member, field, value)

    after_data = {
        "kick_username": member.kick_username,
        "rainbet_username": member.rainbet_username,
        "status": member.status,
    }

    record_audit_log(
        db,
        streamer_id=account.streamer_id,
        action="member_updated",
        actor_role=account.role,
        target_type="member",
        target_id=member.id,
        before_data=before_data,
        after_data=after_data,
        source="dashboard",
    )

    try:
        db.commit()
        db.refresh(member)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "message": "Member updated successfully.",
        "member": {
            "id": member.id,
            "discord_id": member.discord_id,
            "kick_username": member.kick_username,
            "rainbet_username": member.rainbet_username,
            "status": member.status,
        },
    }


@router.delete("/{user_id}")
def delete_member(user_id: int, confirm: bool = Query(False),
    account: DashboardAccount = Depends(require_owner_or_admin),
    db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "Explicit member deletion confirmation is required.")
    try:
        result = remove_member(db, account.streamer_id, user_id, account.role)
        db.commit()
        return result
    except MemberRemovalError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, str(exc)) from exc
    except Exception:
        db.rollback()
        raise
