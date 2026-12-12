"""Read-only authenticated audit history. Never expose credentials or raw before/after payloads."""
from fastapi import APIRouter, Depends, Query
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from backend.app.api.auth_dependencies import get_current_dashboard_user
from backend.app.api.platform_auth_dependencies import get_current_platform_account
from backend.app.database.dependencies import get_db
from backend.app.models.audit_log import AuditLog
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.platform_account import PlatformAccount

router = APIRouter(tags=["Audit Logs"])

# Filtering is presentation-only. Never delete system records that another
# feature (such as the last random slot pick) relies on.
ROUTINE_AUDIT_ACTIONS = {
    "slot_request_randomly_selected", "slot_request_renamed",
    "slot_request_completed", "slot_request_removed",
    "slot_request_added",
}



def _serialize(log: AuditLog) -> dict:
    return {
        "id": log.id,
        "streamer_id": log.streamer_id,
        "action": log.action,
        "target_type": log.target_type,
        "target_id": log.target_id,
        "actor_role": log.actor_role,
        "source": log.source,
        "created_at": log.created_at,
    }


@router.get("/dashboard/audit-logs")
def streamer_audit_history(
    limit: int = Query(default=100, ge=1, le=200),
    major_only: bool = Query(default=True),
    account: DashboardAccount = Depends(get_current_dashboard_user),
    db: Session = Depends(get_db),
):
    query = db.query(AuditLog).filter(AuditLog.streamer_id == account.streamer_id, AuditLog.created_at >= datetime.now(timezone.utc)-timedelta(days=30))
    if major_only:
        query = query.filter(AuditLog.action.notin_(ROUTINE_AUDIT_ACTIONS))
    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
    return {"success": True, "audit_logs": [_serialize(log) for log in logs]}


@router.get("/platform/audit-logs")
def platform_audit_history(
    streamer_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=100, ge=1, le=200),
    account: PlatformAccount = Depends(get_current_platform_account),
    db: Session = Depends(get_db),
):
    query = db.query(AuditLog)
    if streamer_id is not None:
        query = query.filter(AuditLog.streamer_id == streamer_id)
    logs = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).all()
    return {"success": True, "audit_logs": [_serialize(log) for log in logs]}
