
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.streamer import Streamer
from backend.app.api.staff_permissions import enforce_tab_access
from backend.app.services.dashboard_session_service import (
    validate_dashboard_session,
)


def get_current_dashboard_user(
    request: Request,
    db: Session = Depends(get_db),
) -> DashboardAccount:
    session_token = request.cookies.get("dashboard_session")

    if not session_token:
        raise HTTPException(
            status_code=401,
            detail="Dashboard authentication required.",
        )

    dashboard_session = validate_dashboard_session(
        db,
        session_token,
    )

    if dashboard_session is None:
        raise HTTPException(
            status_code=401,
            detail="Dashboard session is invalid or expired.",
        )

    account = (
        db.query(DashboardAccount)
        .filter(
            DashboardAccount.id == dashboard_session.dashboard_account_id,
            DashboardAccount.streamer_id == dashboard_session.streamer_id,
            DashboardAccount.is_active.is_(True),
            DashboardAccount.role.in_(["owner", "admin", "moderator"]),
        )
        .first()
    )

    if account is None:
        raise HTTPException(
            status_code=403,
            detail="You do not have dashboard access.",
        )

    streamer = (
        db.query(Streamer)
        .filter(
            Streamer.id == account.streamer_id,
            Streamer.is_active.is_(True),
        )
        .first()
    )

    if streamer is None:
        raise HTTPException(
            status_code=403,
            detail="The streamer service is inactive.",
        )

    from backend.app.services.service_policy import enforce_dashboard_policy
    enforce_dashboard_policy(db, account.streamer_id, request.url.path)
    # Enforce Owner-configured dashboard tab grants at the API boundary.
    enforce_tab_access(account, request.url.path)
    return account


def require_roles(*allowed_roles: str):
    valid_roles = {"owner", "admin", "moderator"}

    if not allowed_roles or not set(allowed_roles).issubset(valid_roles):
        raise ValueError("Invalid dashboard roles configured.")

    def role_dependency(
        account: DashboardAccount = Depends(get_current_dashboard_user),
    ) -> DashboardAccount:
        if account.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to perform this action.",
            )

        return account

    return role_dependency


def require_owner(
    account: DashboardAccount = Depends(
        require_roles("owner")
    ),
) -> DashboardAccount:
    return account


def require_owner_or_admin(
    account: DashboardAccount = Depends(
        require_roles("owner", "admin")
    ),
) -> DashboardAccount:
    return account
