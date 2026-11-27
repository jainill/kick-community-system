"""Owner-only dashboard staff administration. Credentials never appear in audit logs."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.auth_dependencies import require_owner
from backend.app.api.staff_permissions import TABS, DEFAULT_MODERATOR_TABS, resolved_permissions
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.dashboard_session import DashboardSession
from backend.app.services.audit_service import record_audit_log
from backend.app.services.password_service import hash_password

router = APIRouter(prefix="/dashboard/accounts", tags=["Dashboard Account Management"])

class CreateDashboardAccountRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["moderator"] = "moderator"

class PermissionUpdate(BaseModel):
    tabs: list[str] = Field(default_factory=list, max_length=len(TABS))

class PasswordReset(BaseModel):
    password: str = Field(min_length=12, max_length=256)


def find_staff(db: Session, owner: DashboardAccount, account_id: int):
    target = db.query(DashboardAccount).filter(
        DashboardAccount.streamer_id == owner.streamer_id,
        DashboardAccount.id == account_id,
    ).first()
    if target is None:
        raise HTTPException(404, "Dashboard account not found.")
    if target.role == "owner":
        raise HTTPException(403, "Owner accounts cannot be modified here.")
    return target


def revoke_sessions(db: Session, target: DashboardAccount):
    now = datetime.now(timezone.utc)
    for session in db.query(DashboardSession).filter(
        DashboardSession.streamer_id == target.streamer_id,
        DashboardSession.dashboard_account_id == target.id,
        DashboardSession.revoked_at.is_(None),
    ).all():
        session.revoked_at = now


def serialize(account):
    return {"id": account.id, "username": account.username, "role": account.role,
            "is_active": account.is_active, "created_at": account.created_at,
            "tab_permissions": resolved_permissions(account)}


@router.post("")
def create_dashboard_account(
    payload: CreateDashboardAccountRequest,
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    username = payload.username.strip().lower()
    if not username or any(c.isspace() for c in username):
        raise HTTPException(400, "Username cannot be empty or contain spaces.")
    if db.query(DashboardAccount).filter(
        DashboardAccount.streamer_id == owner.streamer_id,
        DashboardAccount.username == username,
    ).first():
        raise HTTPException(409, "This username is already in use.")
    account = DashboardAccount(
        streamer_id=owner.streamer_id,
        username=username,
        password_hash=hash_password(payload.password),
        role="moderator",
        tab_permissions=list(DEFAULT_MODERATOR_TABS),
        is_active=True,
        created_by_dashboard_account_id=owner.id,
    )
    try:
        db.add(account)
        db.flush()
        record_audit_log(db, streamer_id=owner.streamer_id,
            action="staff_account_created", actor_role="owner",
            target_type="dashboard_account", target_id=str(account.id),
            after_data={"role": "moderator"}, source="dashboard")
        db.commit(); db.refresh(account)
    except IntegrityError:
        db.rollback();raise HTTPException(409, "This username is already in use.")
    except Exception:
        db.rollback();raise
    return {"success": True, "message": "Moderator account created.", "account": serialize(account)}


@router.get("")
def list_dashboard_accounts(
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    accounts = db.query(DashboardAccount).filter(
        DashboardAccount.streamer_id == owner.streamer_id,
    ).order_by(DashboardAccount.id.asc()).all()
    return {"success": True, "accounts": [serialize(a) for a in accounts],
            "available_tabs": list(TABS)}


@router.patch("/{account_id}/status")
def update_dashboard_account_status(
    account_id: int, is_active: bool,
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    target = find_staff(db, owner, account_id)
    prior = bool(target.is_active)
    try:
        target.is_active = is_active
        if not is_active:
            revoke_sessions(db, target)
        record_audit_log(db, streamer_id=owner.streamer_id,
            action="staff_account_status_changed", actor_role="owner",
            target_type="dashboard_account", target_id=str(target.id),
            before_data={"is_active": prior}, after_data={"is_active": is_active}, source="dashboard")
        db.commit()
    except Exception:
        db.rollback();raise
    return {"success": True, "message": "Account status updated.",
            "account_id": target.id, "is_active": target.is_active}


@router.put("/{account_id}/permissions")
def set_staff_permissions(
    account_id: int, payload: PermissionUpdate,
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    if len(payload.tabs) != len(set(payload.tabs)) or any(t not in TABS for t in payload.tabs):
        raise HTTPException(422, "Invalid or duplicate dashboard tabs.")
    target = find_staff(db, owner, account_id)
    before = resolved_permissions(target)
    after = [t for t in TABS if t in payload.tabs]
    if before != after:
        try:
            target.tab_permissions = after
            revoke_sessions(db, target)  # Do not leave stale grants in active browser sessions.
            record_audit_log(db, streamer_id=owner.streamer_id,
                action="staff_tab_permissions_changed", actor_role="owner",
                target_type="dashboard_account", target_id=str(target.id),
                before_data={"tabs": before}, after_data={"tabs": after}, source="dashboard")
            db.commit()
        except Exception:
            db.rollback();raise
    return {"success": True, "account_id": target.id, "tab_permissions": after,
            "message": "Permissions saved. Staff must log in again if permissions changed."}


@router.post("/{account_id}/reset-password")
def reset_staff_password(
    account_id: int, payload: PasswordReset,
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    target = find_staff(db, owner, account_id)
    try:
        target.password_hash = hash_password(payload.password)
        revoke_sessions(db, target)
        # Never store passwords or hashes in audit payloads.
        record_audit_log(db, streamer_id=owner.streamer_id,
            action="staff_password_reset", actor_role="owner",
            target_type="dashboard_account", target_id=str(target.id),
            after_data={"sessions_revoked": True}, source="dashboard")
        db.commit()
    except Exception:
        db.rollback();raise
    return {"success": True, "message": "Password reset. Existing sessions revoked."}
