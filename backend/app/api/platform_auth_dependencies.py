
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.database.dependencies import get_db
from backend.app.core.config import get_settings
from backend.app.services.platform_access_security import require_allowed_ip
from backend.app.models.platform_account import PlatformAccount
from backend.app.services.platform_session_service import (
    validate_platform_session,
)


def get_current_platform_account(
    request: Request,
    db: Session = Depends(get_db),
) -> PlatformAccount:
    require_allowed_ip(request, get_settings())
    session_token = request.cookies.get("platform_session")

    if not session_token:
        raise HTTPException(
            status_code=401,
            detail="Platform authentication required.",
        )

    platform_session = validate_platform_session(
        db,
        session_token,
    )

    if platform_session is None:
        raise HTTPException(
            status_code=401,
            detail="Platform session is invalid or expired.",
        )

    account = (
        db.query(PlatformAccount)
        .filter(
            PlatformAccount.id == platform_session.platform_account_id,
            PlatformAccount.is_active.is_(True),
        )
        .first()
    )

    if account is None:
        raise HTTPException(
            status_code=403,
            detail="Platform account is inactive.",
        )

    return account
