"""Platform Owner-only, password-confirmed requests to the independent controller."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from pydantic import ConfigDict

from backend.app.api.owner_control import ConfirmAction, private
from backend.app.api.owner_database import reauthenticate
from backend.app.api.platform_auth_dependencies import get_current_platform_account
from backend.app.core.config import get_settings
from backend.app.database.dependencies import get_db
from backend.app.models.platform_account import PlatformAccount
from backend.app.services.audit_service import record_audit_log
from backend.app.services import service_controller as controller

router = APIRouter(prefix="/platform/control/services", tags=["Platform service management"])


class ServiceRequest(ConfirmAction):
    model_config = ConfigDict(extra="forbid")
    action: Literal["restart", "stop", "start", "recover", "check"]
    target: Literal["backend", "nginx", "discord", "tunnel", "all"]


def activated():
    settings = get_settings()
    return settings.APP_ENV == "production" and settings.SERVICE_MANAGEMENT_ENABLED


@router.get("")
def status(response: Response, owner: PlatformAccount = Depends(get_current_platform_account)):
    private(response)
    if not activated():
        return {"available": False, "reason": "Independent service controller is not enabled in this environment."}
    try:
        return controller.snapshot()
    except (OSError, RuntimeError, ValueError):
        return {"available": False, "reason": "Controller storage or status is unavailable. Check via SSH."}


@router.post("/jobs", status_code=202)
def request_job(payload: ServiceRequest, response: Response,
                owner: PlatformAccount = Depends(get_current_platform_account),
                db: Session = Depends(get_db)):
    private(response)
    if not activated():
        raise HTTPException(503, "Independent service controller is not enabled.")
    if (payload.action, payload.target) not in controller.ACTIONS:
        raise HTTPException(400, "Service operation is not allowed.")
    # Uses the existing durable, row-locked reauthentication rate limit.
    reauthenticate(db, owner, payload)

    def audit_request(job):
        record_audit_log(db, action="platform_service_operation_requested",
                         actor_platform_account_id=owner.id, actor_role="platform_owner",
                         target_type="service_job", target_id=job["id"],
                         after_data={"action": job["action"], "target": job["target"]},
                         source="platform")
        db.commit()

    try:
        return controller.submit(payload.action, payload.target, owner.id, audit_request)
    except controller.ControllerError as exc:
        raise HTTPException(409, str(exc)) from None
    except (OSError, ValueError):
        raise HTTPException(503, "Controller storage unavailable. Check status before retrying.") from None
