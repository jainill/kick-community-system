
from datetime import datetime, timedelta, timezone
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.services.platform_access_security import require_allowed_ip
from backend.app.services.owner_email import notify_owner_login
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.database.dependencies import get_db
from backend.app.models.platform_account import PlatformAccount
from backend.app.api.platform_auth_dependencies import (
    get_current_platform_account,
)
from backend.app.services.password_service import verify_password
from backend.app.services.owner_security import record_login, encrypt_connection_ip
from backend.app.services.platform_session_service import (
    create_platform_session,
    revoke_platform_session,
)


router = APIRouter(prefix="/platform/auth", tags=["Platform Authentication"])


class PlatformLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


def set_platform_cookie(response: Response, token: str):
    settings = get_settings()

    response.set_cookie(
        key="platform_session",
        value=token,
        httponly=True,
        secure=settings.DASHBOARD_SESSION_HTTPS_ONLY,
        samesite="lax",
        max_age=settings.PLATFORM_SESSION_MAX_AGE,
        path="/",
    )


def failed_login(db, request, settings, account):
    if account is None:
        record_login(db, request, "platform", False)
        return
    # Hold the account row lock through the failure event commit.
    db.add(OwnerSecurityEvent(scope="platform", successful=False, account_id=account.id,
        encrypted_ip=encrypt_connection_ip(request, settings), created_at=datetime.now(timezone.utc)))
    db.commit()


@router.post("/login")
def platform_login(
    payload: PlatformLoginRequest,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    settings = get_settings()
    require_allowed_ip(request, settings)
    username = payload.username.strip().lower()

    account = (
        db.query(PlatformAccount)
        .filter(
            PlatformAccount.username == username,
            PlatformAccount.is_active.is_(True),
        )
        .with_for_update()
        .first()
    )

    if account:
        recent_failures = db.query(OwnerSecurityEvent).filter(
            OwnerSecurityEvent.scope == 'platform', OwnerSecurityEvent.account_id == account.id,
            OwnerSecurityEvent.successful.is_(False),
            OwnerSecurityEvent.created_at > datetime.now(timezone.utc) - timedelta(minutes=5),
        ).count()
        if recent_failures >= 10:
            raise HTTPException(429, 'Too many failed sign-in attempts. Try again later.')
    if not account or not verify_password(
        payload.password,
        account.password_hash if account else None,
    ):
        failed_login(db, request, settings, account)
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password.",
        )

    token, _ = create_platform_session(db, account.id)
    record_login(db, request, "platform", True, account_id=account.id)
    set_platform_cookie(response, token)
    if getattr(settings, "OWNER_EMAIL_LOGIN_ALERTS", False) and username == settings.PLATFORM_EMAIL_USERNAME:
        background_tasks.add_task(notify_owner_login, settings)

    return {
        "message": "Platform Owner login successful.",
        "account": {
            "id": account.id,
            "username": account.username,
        },
    }


@router.post("/logout")
def platform_logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    token = request.cookies.get("platform_session")

    if token:
        revoke_platform_session(db, token)

    response.delete_cookie(
        key="platform_session",
        path="/",
        httponly=True,
        secure=get_settings().DASHBOARD_SESSION_HTTPS_ONLY,
        samesite="lax",
    )

    return {"message": "Logged out successfully."}


@router.get("/me")
def platform_me(
    account: PlatformAccount = Depends(get_current_platform_account),
):
    return {
        "id": account.id,
        "username": account.username,
        "is_active": account.is_active,
    }
