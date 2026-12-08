
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.services.service_policy import effective_permissions, enforce_dashboard_policy
from backend.app.models.streamer import Streamer
from backend.app.api.auth_dependencies import get_current_dashboard_user
from backend.app.services.password_service import verify_password
from backend.app.services.owner_security import record_login
from backend.app.services.dashboard_session_service import (
    create_dashboard_session,
    revoke_dashboard_session,
)


router = APIRouter(prefix="/auth", tags=["Authentication"])


class DashboardLoginRequest(BaseModel):
    streamer_slug: str = Field(min_length=1, max_length=100)
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


def set_dashboard_cookie(response: Response, token: str):
    settings = get_settings()

    response.set_cookie(
        key="dashboard_session",
        value=token,
        max_age=settings.DASHBOARD_SESSION_MAX_AGE,
        httponly=True,
        secure=settings.DASHBOARD_SESSION_HTTPS_ONLY,
        samesite="lax",
        path="/",
    )


@router.post("/login")
def dashboard_login(
    payload: DashboardLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    streamer_slug = payload.streamer_slug.strip().lower()
    username = payload.username.strip().lower()

    streamer = (
        db.query(Streamer)
        .filter(
            Streamer.slug == streamer_slug,
            Streamer.is_active.is_(True),
        )
        .first()
    )

    if not streamer:
        record_login(db, request, "streamer", False)
        raise HTTPException(
            status_code=401,
            detail="Invalid streamer or login credentials.",
        )

    account = (
        db.query(DashboardAccount)
        .filter(
            DashboardAccount.streamer_id == streamer.id,
            DashboardAccount.username == username,
            DashboardAccount.is_active.is_(True),
        )
        .with_for_update()
        .first()
    )

    if not account or not verify_password(
        payload.password,
        account.password_hash if account else None,
    ):
        record_login(db, request, "streamer", False, streamer.id, account.id if account else None)
        raise HTTPException(
            status_code=401,
            detail="Invalid streamer or login credentials.",
        )

    enforce_dashboard_policy(db, streamer.id, "/auth/login")
    session_token, _ = create_dashboard_session(
        db=db,
        dashboard_account_id=account.id,
        streamer_id=streamer.id,
    )

    record_login(db, request, "streamer", True, streamer.id, account.id)
    set_dashboard_cookie(response, session_token)

    return {
        "success": True,
        "message": "Dashboard login successful.",
        "account": {
            "id": account.id,
            "username": account.username,
            "role": account.role,
            "tab_permissions": effective_permissions(db, account),
        },
        "streamer": {
            "id": streamer.id,
            "name": streamer.name,
            "slug": streamer.slug,
        },
    }


@router.post("/logout")
def dashboard_logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    session_token = request.cookies.get("dashboard_session")

    if session_token:
        revoke_dashboard_session(db=db, session_token=session_token)

    response.delete_cookie(
        key="dashboard_session",
        path="/",
        httponly=True,
        secure=get_settings().DASHBOARD_SESSION_HTTPS_ONLY,
        samesite="lax",
    )

    return {
        "success": True,
        "message": "Logged out successfully.",
    }


@router.get("/me")
def dashboard_me(
    current_account: DashboardAccount = Depends(
        get_current_dashboard_user
    ),
    db: Session = Depends(get_db),
):
    streamer = (
        db.query(Streamer)
        .filter(Streamer.id == current_account.streamer_id)
        .first()
    )

    if streamer is None:
        raise HTTPException(
            status_code=403,
            detail="Streamer configuration not found.",
        )

    return {
        "success": True,
        "account": {
            "id": current_account.id,
            "username": current_account.username,
            "role": current_account.role,
            "tab_permissions": effective_permissions(db, current_account),
        },
        "streamer": {
            "id": streamer.id,
            "name": streamer.name,
            "slug": streamer.slug,
        },
    }


@router.get("/notice")
def current_notice(response: Response, account: DashboardAccount = Depends(get_current_dashboard_user), db: Session = Depends(get_db)):
    from backend.app.services.platform_operations import active_notice
    response.headers["Cache-Control"] = "no-store"
    return {"notice": active_notice(db, account.streamer_id)}
