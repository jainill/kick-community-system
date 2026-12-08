from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func, desc

from backend.app.database.dependencies import get_db
from backend.app.api.auth_dependencies import get_current_dashboard_user
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.user import User
from backend.app.models.points_account import PointsAccount
from backend.app.models.giveaway import Giveaway
from backend.app.models.audit_log import AuditLog
from backend.app.models.system_setting import SystemSetting

router = APIRouter(
    prefix="/dashboard",
    tags=["Streamer Dashboard"],
)


@router.get("/overview")
def get_dashboard_overview(
    account: DashboardAccount = Depends(get_current_dashboard_user),
    db: Session = Depends(get_db),
):
    streamer_id = account.streamer_id

    total_members = db.query(User).filter(
        User.streamer_id == streamer_id, User.status != "deleted"
    ).count()

    approved_members = db.query(User).filter(
        User.streamer_id == streamer_id,
        User.status == "approved",
    ).count()

    review_members = db.query(User).filter(
        User.streamer_id == streamer_id,
        User.status == "review",
    ).count()

    total_points_issued = db.query(
        func.coalesce(func.sum(PointsAccount.lifetime_earned), 0)
    ).filter(
        PointsAccount.streamer_id == streamer_id
    ).scalar()

    active_giveaways = db.query(Giveaway).filter(
        Giveaway.streamer_id == streamer_id,
        Giveaway.is_active.is_(True),
    ).count()

    hide_setting = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == "dashboard_view",
        SystemSetting.key == "activity_hidden_through_id",
    ).first()
    hidden_id = int((hide_setting.value or {}).get("max_id", 0)) if hide_setting else 0
    recent_activity = db.query(AuditLog).filter(
        AuditLog.streamer_id == streamer_id,
        AuditLog.id > hidden_id,
    ).order_by(
        desc(AuditLog.created_at),
        desc(AuditLog.id),
    ).limit(8).all()

    return {
        "success": True,
        "streamer": {
            "id": account.streamer_id,
        },
        "members": {
            "total": total_members,
            "approved": approved_members,
            "review": review_members,
        },
        "points": {
            "total_issued": int(total_points_issued or 0),
        },
        "giveaways": {
            "active": active_giveaways,
        },
        "recent_activity": [
            {
                "id": event.id,
                "action": event.action,
                "target_type": event.target_type,
                "target_id": event.target_id,
                "actor_role": event.actor_role,
                "source": event.source,
                "created_at": event.created_at,
            }
            for event in recent_activity
        ],
    }


@router.post("/overview/activity/clear")
def clear_visible_activity(
    account: DashboardAccount = Depends(get_current_dashboard_user),
    db: Session = Depends(get_db),
):
    """Hide past activity in this tenant's overview; preserve original audit records."""
    streamer_id = account.streamer_id
    highest_id = db.query(func.max(AuditLog.id)).filter(AuditLog.streamer_id == streamer_id).scalar() or 0
    setting = db.query(SystemSetting).filter(
        SystemSetting.streamer_id == streamer_id,
        SystemSetting.category == "dashboard_view",
        SystemSetting.key == "activity_hidden_through_id",
    ).first()
    if setting is None:
        setting = SystemSetting(streamer_id=streamer_id, category="dashboard_view",
                                key="activity_hidden_through_id", description="Overview activity display cutoff")
        db.add(setting)
    old_id = int((setting.value or {}).get("max_id", 0))
    setting.value = {"max_id": max(old_id, int(highest_id))}
    db.commit()
    return {"success": True, "message": "Old activity hidden from overview; audit records preserved."}
