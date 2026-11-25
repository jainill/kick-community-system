
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.dashboard_session import DashboardSession
from backend.app.api.auth_dependencies import require_owner
from backend.app.services.password_service import hash_password


router = APIRouter(
    prefix="/dashboard/accounts",
    tags=["Dashboard Account Management"],
)


class CreateDashboardAccountRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=12, max_length=256)
    role: Literal["admin", "moderator"] = "admin"


@router.post("")
def create_dashboard_account(
    payload: CreateDashboardAccountRequest,
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    username = payload.username.strip().lower()

    if not username or any(character.isspace() for character in username):
        raise HTTPException(
            status_code=400,
            detail="Username cannot be empty or contain spaces.",
        )

    existing = (
        db.query(DashboardAccount)
        .filter(
            DashboardAccount.streamer_id == owner.streamer_id,
            DashboardAccount.username == username,
        )
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail="This username is already in use.",
        )

    account = DashboardAccount(
        streamer_id=owner.streamer_id,
        username=username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
        created_by_dashboard_account_id=owner.id,
    )

    try:
        db.add(account)
        db.commit()
        db.refresh(account)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This username is already in use.",
        )

    return {
        "success": True,
        "message": "Dashboard account created successfully.",
        "account": {
            "id": account.id,
            "username": account.username,
            "role": account.role,
            "is_active": account.is_active,
        },
    }


@router.get("")
def list_dashboard_accounts(
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    accounts = (
        db.query(DashboardAccount)
        .filter(
            DashboardAccount.streamer_id == owner.streamer_id,
        )
        .order_by(DashboardAccount.id.asc())
        .all()
    )

    return {
        "success": True,
        "accounts": [
            {
                "id": account.id,
                "username": account.username,
                "role": account.role,
                "is_active": account.is_active,
                "created_at": account.created_at,
            }
            for account in accounts
        ],
    }


@router.patch("/{account_id}/status")
def update_dashboard_account_status(
    account_id: int,
    is_active: bool,
    owner: DashboardAccount = Depends(require_owner),
    db: Session = Depends(get_db),
):
    if account_id == owner.id:
        raise HTTPException(
            status_code=400,
            detail="You cannot change your own account status here.",
        )

    account = (
        db.query(DashboardAccount)
        .filter(
            DashboardAccount.id == account_id,
            DashboardAccount.streamer_id == owner.streamer_id,
        )
        .first()
    )

    if account is None:
        raise HTTPException(
            status_code=404,
            detail="Dashboard account not found.",
        )

    if account.role == "owner":
        raise HTTPException(
            status_code=403,
            detail="Owner accounts cannot be modified here.",
        )

    account.is_active = is_active

    if not is_active:
        sessions = (
            db.query(DashboardSession)
            .filter(
                DashboardSession.dashboard_account_id == account.id,
                DashboardSession.revoked_at.is_(None),
            )
            .all()
        )

        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)

        for session in sessions:
            session.revoked_at = now

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "message": (
            "Dashboard account activated."
            if is_active
            else "Dashboard account deactivated."
        ),
        "account_id": account.id,
        "is_active": account.is_active,
    }
