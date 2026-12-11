"""Platform-only administrative directory and security operations."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from backend.app.api.platform_auth_dependencies import get_current_platform_account
from backend.app.core.config import get_settings
from backend.app.database.dependencies import get_db
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.streamer import Streamer
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.dashboard_session import DashboardSession
from backend.app.models.user import User
from backend.app.models.kick_connection import KickConnection
from backend.app.models.owner_security_event import OwnerSecurityEvent
from backend.app.services.audit_service import record_audit_log
from backend.app.services.owner_security import cutoff, reveal_ip, connection_ip_status
from backend.app.services.password_service import verify_password

router = APIRouter(prefix="/platform/control", tags=["Platform Control"])


def private(response):
    response.headers["Cache-Control"] = "no-store"


def audit(db, owner, action, target_type, target_id):
    # Keep private owner actions out of tenant-scoped audit responses.
    record_audit_log(db, action=action, actor_platform_account_id=owner.id,
        actor_role="platform_owner", target_type=target_type, target_id=target_id, source="platform")


def tenant(db, streamer_id):
    row = db.get(Streamer, streamer_id)
    if row is None:
        raise HTTPException(404, "Streamer not found")
    return row


def active_sessions(db, streamer_id):
    return db.query(DashboardSession).filter(DashboardSession.streamer_id == streamer_id,
        DashboardSession.revoked_at.is_(None), DashboardSession.expires_at > datetime.now(timezone.utc))


@router.get("/hierarchy")
def hierarchy(response: Response, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response)
    rows = db.query(Streamer).order_by(Streamer.id).offset(offset).limit(limit).all()
    ids = [r.id for r in rows]
    staff = dict(db.query(DashboardAccount.streamer_id, func.count(DashboardAccount.id)).filter(DashboardAccount.streamer_id.in_(ids)).group_by(DashboardAccount.streamer_id).all())
    members = dict(db.query(User.streamer_id, func.count(User.id)).filter(User.streamer_id.in_(ids), User.status != "deleted").group_by(User.streamer_id).all())
    connected = set(x[0] for x in db.query(KickConnection.streamer_id).filter(KickConnection.streamer_id.in_(ids), KickConnection.is_connected.is_(True)).all())
    return {"total": db.query(Streamer).count(), "streamers": [{"id":r.id,"name":r.name,"slug":r.slug,"active":r.is_active,"staff":staff.get(r.id,0),"members":members.get(r.id,0),"kick_configured":r.id in connected,"discord_configured":bool(r.discord_guild_id)} for r in rows]}


@router.get("/streamers/{streamer_id}/staff")
def staff(streamer_id: int, response: Response, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); tenant(db, streamer_id)
    query = db.query(DashboardAccount).filter(DashboardAccount.streamer_id == streamer_id)
    rows = query.order_by(DashboardAccount.id).offset(offset).limit(limit).all()
    counts = dict(active_sessions(db, streamer_id).with_entities(DashboardSession.dashboard_account_id, func.count(DashboardSession.id)).group_by(DashboardSession.dashboard_account_id).all())
    return {"total":query.count(),"staff":[{"id":r.id,"username":r.username,"role":r.role,"active":r.is_active,"sessions":counts.get(r.id,0)} for r in rows]}


@router.get("/streamers/{streamer_id}/members")
def members(streamer_id: int, response: Response, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); tenant(db, streamer_id)
    query = db.query(User).filter(User.streamer_id == streamer_id, User.status != "deleted")
    rows = query.order_by(User.id).offset(offset).limit(limit).all()
    result = {"total":query.count(),"members":[{"id":r.id,"discord_id":r.discord_id,"kick_username":r.kick_username,"rainbet_username":r.rainbet_username,"status":r.status} for r in rows]}
    audit(db, owner, "platform_community_directory_viewed", "streamer", streamer_id); db.commit()
    return result


@router.get("/community/members")
def community_members(response: Response, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    streamer_id: int | None = Query(None, ge=1),
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    """Read-only, owner-only directory across registered communities.

    Uses the existing per-streamer member visibility rules. Unassigned and
    deleted registrations are excluded; never joins network/security records.
    """
    private(response)
    if streamer_id is not None:
        tenant(db, streamer_id)
    query = db.query(User, Streamer.name.label("streamer_name")).join(
        Streamer, Streamer.id == User.streamer_id).filter(User.status != "deleted")
    if streamer_id is not None:
        query = query.filter(User.streamer_id == streamer_id)
    total = query.count()
    rows = query.order_by(User.streamer_id, User.id).offset(offset).limit(limit).all()
    result = {"total": total, "members": [
        {"id": member.id, "streamer_id": member.streamer_id, "streamer_name": name,
         "discord_id": member.discord_id, "kick_username": member.kick_username,
         "rainbet_username": member.rainbet_username, "status": member.status}
        for member, name in rows]}
    audit(db, owner, "platform_community_directory_viewed", "streamer" if streamer_id is not None else "community_directory", streamer_id)
    db.commit()
    return result


@router.get("/streamers/{streamer_id}/sessions")
def sessions(streamer_id: int, response: Response, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); tenant(db, streamer_id)
    query = active_sessions(db, streamer_id)
    rows = query.order_by(DashboardSession.id.desc()).offset(offset).limit(limit).all()
    return {"total":query.count(),"sessions":[{"id":r.id,"account_id":r.dashboard_account_id,"created_at":r.created_at,"expires_at":r.expires_at} for r in rows]}


class ConfirmAction(BaseModel):
    password: str = Field(min_length=1,max_length=256)


def confirm(owner, payload):
    if not verify_password(payload.password, owner.password_hash):
        raise HTTPException(403, "Owner verification failed")


@router.post("/streamers/{streamer_id}/sessions/{session_id}/revoke")
def revoke(streamer_id: int, session_id: int, payload: ConfirmAction, response: Response,
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); confirm(owner,payload); tenant(db,streamer_id)
    changed = active_sessions(db,streamer_id).filter(DashboardSession.id==session_id).update({DashboardSession.revoked_at:datetime.now(timezone.utc)},synchronize_session=False)
    if not changed: raise HTTPException(404,"Active session not found")
    audit(db,owner,"platform_session_revoked","dashboard_session",session_id); db.commit()
    return {"success":True}


@router.post("/streamers/{streamer_id}/staff/{account_id}/revoke-sessions")
def revoke_staff(streamer_id: int, account_id: int, payload: ConfirmAction, response: Response,
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); confirm(owner,payload); tenant(db,streamer_id)
    if not db.query(DashboardAccount).filter_by(id=account_id,streamer_id=streamer_id).first(): raise HTTPException(404,"Staff account not found")
    changed=active_sessions(db,streamer_id).filter(DashboardSession.dashboard_account_id==account_id).update({DashboardSession.revoked_at:datetime.now(timezone.utc)},synchronize_session=False)
    audit(db,owner,"platform_staff_sessions_revoked","dashboard_account",account_id); db.commit()
    return {"success":True,"revoked":changed}


@router.get("/security")
def security(response: Response, streamer_id: int | None = Query(None,ge=1), offset: int = Query(0,ge=0),limit: int = Query(50,ge=1,le=100),
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response)
    db.query(OwnerSecurityEvent).filter(OwnerSecurityEvent.created_at<cutoff()).delete(synchronize_session=False)
    query=db.query(OwnerSecurityEvent).filter(OwnerSecurityEvent.created_at>=cutoff())
    if streamer_id is not None: query=query.filter(OwnerSecurityEvent.streamer_id==streamer_id)
    rows=query.order_by(OwnerSecurityEvent.id.desc()).offset(offset).limit(limit).all()
    settings=get_settings()
    result={"total":query.count(),"ip_enabled":bool(settings.OWNER_LOGIN_IP_ENABLED and settings.OWNER_LOGIN_IP_KEY),"ip_status":connection_ip_status(settings),"events":[{"id":r.id,"scope":r.scope,"streamer_id":r.streamer_id,"account_id":r.account_id,"successful":r.successful,"connection_ip":reveal_ip(r.encrypted_ip,settings),"created_at":r.created_at} for r in rows]}
    audit(db,owner,"platform_login_security_viewed","security_events",streamer_id); db.commit()
    return result


class StaffStatus(ConfirmAction):
    active: bool


@router.post("/streamers/{streamer_id}/staff/{account_id}/status")
def set_staff_status(streamer_id: int, account_id: int, payload: StaffStatus, response: Response,
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); confirm(owner, payload)
    # Serialize changes made through this control center per streamer.
    if db.query(Streamer).filter_by(id=streamer_id).with_for_update().first() is None:
        raise HTTPException(404, "Streamer not found")
    staff_account = db.query(DashboardAccount).filter_by(id=account_id,streamer_id=streamer_id).with_for_update().first()
    if staff_account is None: raise HTTPException(404, "Staff account not found")
    if not payload.active and staff_account.is_active and staff_account.role == "owner":
        other = db.query(DashboardAccount).filter(DashboardAccount.streamer_id==streamer_id,
            DashboardAccount.role=="owner",DashboardAccount.is_active.is_(True),DashboardAccount.id!=account_id).first()
        if other is None: raise HTTPException(409,"Cannot disable the last active streamer owner; suspend the service instead")
    staff_account.is_active=payload.active
    revoked=0
    if not payload.active:
        revoked=active_sessions(db,streamer_id).filter(DashboardSession.dashboard_account_id==account_id).update({DashboardSession.revoked_at:datetime.now(timezone.utc)},synchronize_session=False)
    audit(db,owner,"platform_staff_activated" if payload.active else "platform_staff_disabled","dashboard_account",account_id);db.commit()
    return {"success":True,"active":payload.active,"revoked":revoked}


@router.get("/streamers/{streamer_id}/registration-security")
def registration_security(streamer_id: int, response: Response, offset: int = Query(0,ge=0),limit: int = Query(50,ge=1,le=100),
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    from backend.app.models.community_registration import CommunityRegistrationEvent
    from backend.app.services.community_registration import reveal_registration_ip
    private(response); tenant(db,streamer_id)
    db.query(CommunityRegistrationEvent).filter(CommunityRegistrationEvent.created_at<cutoff()).delete(synchronize_session=False)
    query=db.query(CommunityRegistrationEvent,User).outerjoin(User,(User.id==CommunityRegistrationEvent.user_id)&(User.streamer_id==CommunityRegistrationEvent.streamer_id)).filter(CommunityRegistrationEvent.streamer_id==streamer_id,CommunityRegistrationEvent.created_at>=cutoff())
    total=query.count(); rows=query.order_by(CommunityRegistrationEvent.id.desc()).offset(offset).limit(limit).all()
    settings=get_settings()
    result={"total":total,"registration-security":[{"id":event.id,"event_type":event.event_type,"discord_id":(user.archived_discord_id or user.discord_id) if user else None,"kick_username":user.kick_username if user else None,"rainbet_username":user.rainbet_username if user else None,"connection_ip":reveal_registration_ip(event.encrypted_ip,settings),"created_at":event.created_at} for event,user in rows]}
    audit(db,owner,"platform_registration_security_viewed","streamer",streamer_id);db.commit();return result


# Batch 36C: bounded owner-only operational controls.
from datetime import timedelta
from pydantic import SecretStr
from sqlalchemy import text
from backend.app.models.audit_log import AuditLog
from backend.app.models.community_registration import CommunityRegistrationEvent
from backend.app.models.webhook_event import WebhookEvent
from backend.app.models.notification_delivery import NotificationDelivery
from backend.app.services.password_service import hash_password
from backend.app.services.platform_operations import (ServicePlan, Notice, read_setting, write_setting, plan_status, list_backups)
from backend.app.core.config import BASE_DIR
from fastapi import Request
from backend.app.services.service_policy import DashboardPolicy, dashboard_policy, suspend_expired_streamer

class ResetStaffPassword(ConfirmAction):
    new_password: SecretStr

@router.post("/streamers/{streamer_id}/staff/{account_id}/reset-password")
def reset_staff_password(streamer_id:int, account_id:int, payload:ResetStaffPassword, response:Response,
    owner:PlatformAccount=Depends(get_current_platform_account), db:Session=Depends(get_db)):
    private(response); confirm(owner,payload); tenant(db,streamer_id)
    account=db.query(DashboardAccount).filter_by(id=account_id,streamer_id=streamer_id).with_for_update().first()
    if account is None: raise HTTPException(404,"Staff account not found")
    new=payload.new_password.get_secret_value()
    if not 12<=len(new)<=256: raise HTTPException(422,"New password must contain 12–256 characters.")
    account.password_hash=hash_password(new)
    changed=db.query(DashboardSession).filter_by(streamer_id=streamer_id,dashboard_account_id=account_id,revoked_at=None).update({DashboardSession.revoked_at:datetime.now(timezone.utc)},synchronize_session=False)
    audit(db,owner,"platform_staff_password_reset","dashboard_account",account_id);db.commit()
    return {"success":True,"revoked":changed}

class PlanChange(ConfirmAction):
    plan: ServicePlan

@router.get("/streamers/{streamer_id}/service-plan")
def read_plan(streamer_id:int,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);tenant(db,streamer_id)
    return plan_status(db,streamer_id)

@router.post("/streamers/{streamer_id}/service-plan")
def save_plan(streamer_id:int,payload:PlanChange,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);confirm(owner,payload)
    streamer=db.query(Streamer).filter_by(id=streamer_id).with_for_update().first()
    if streamer is None: raise HTTPException(404,"Streamer not found")
    write_setting(db,streamer_id,'plan',payload.plan.model_dump(mode='json'))
    db.flush()
    suspend_expired_streamer(db,streamer)
    audit(db,owner,"platform_service_plan_updated","streamer",streamer_id);db.commit()
    return plan_status(db,streamer_id)

class NoticeChange(ConfirmAction):
    notice: Notice | None = None
    all_streamers: bool = False

@router.get("/streamers/{streamer_id}/announcement")
def read_notice(streamer_id:int,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);tenant(db,streamer_id)
    return {"notice":read_setting(db,streamer_id,'notice')}

@router.post("/streamers/{streamer_id}/announcement")
def save_notice(streamer_id:int,payload:NoticeChange,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);confirm(owner,payload);tenant(db,streamer_id)
    q=db.query(Streamer)
    if not payload.all_streamers: q=q.filter(Streamer.id==streamer_id)
    rows=q.order_by(Streamer.id).with_for_update().limit(1001).all()
    if len(rows)>1000: raise HTTPException(409,"Select individual streamers for this operation.")
    value=payload.notice.model_dump(mode='json') if payload.notice else None
    for row in rows:
        write_setting(db,row.id,'notice',value)
        audit(db,owner,"platform_announcement_updated","streamer",row.id)
    db.commit();return {"success":True,"updated":len(rows)}

@router.get("/operations/health")
def operations_health(request:Request,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response)
    try:
        database_ok=db.execute(text('SELECT 1')).scalar_one()==1
    except Exception:
        db.rollback();database_ok=False
    task=getattr(request.app.state,'kcms_chat_timer_task',None)
    result={"database":"up" if database_ok else "down","timer":"running" if task is not None and not task.done() else "not verified"}
    if not database_ok: return result
    since=datetime.now(timezone.utc)-timedelta(hours=24)
    result.update(active_services=db.query(Streamer).filter_by(is_active=True).count(),
        suspended_services=db.query(Streamer).filter_by(is_active=False).count(),
        kick_configured=db.query(KickConnection).filter_by(is_connected=True).count(),
        discord_configured=db.query(Streamer).filter(Streamer.discord_guild_id.isnot(None)).count(),
        webhook_failures=db.query(WebhookEvent).filter(WebhookEvent.status=='failed',WebhookEvent.received_at>=since).count(),
        notification_failures=db.query(NotificationDelivery).filter(NotificationDelivery.status=='failed',NotificationDelivery.created_at>=since).count())
    return result

@router.get("/operations/backups")
def operations_backups(response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response)
    return {"archives":list_backups(BASE_DIR/'backups'),"scope":"Local archive catalog only; restore verification not implied."}

@router.get("/operations/audit")
def operations_audit(response:Response,offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100),owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response)
    q=db.query(AuditLog).filter((AuditLog.actor_platform_account_id.isnot(None)) | (AuditLog.source=="platform_expiry"))
    return {"total":q.count(),"events":[{"id":r.id,"action":r.action,"streamer_id":r.streamer_id,"target_type":r.target_type,"target_id":r.target_id,"created_at":r.created_at} for r in q.order_by(AuditLog.id.desc()).offset(offset).limit(limit).all()]}

@router.get("/operations/alerts")
def operations_alerts(response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);since=datetime.now(timezone.utc)-timedelta(days=1)
    # Event-level security alerts, not cross-account profiling. No IP or identifiers of viewers in the feed.
    q=db.query(CommunityRegistrationEvent).filter(CommunityRegistrationEvent.created_at>=since,CommunityRegistrationEvent.event_type.in_(['identity_mismatch','duplicate_details','vpn_retry_required','vpn_check_detected','vpn_check_uncertain','vpn_check_unavailable']))
    reg=[{"event":r.event_type,"streamer_id":r.streamer_id,"created_at":r.created_at} for r in q.order_by(CommunityRegistrationEvent.id.desc()).limit(50).all()]
    login=db.query(OwnerSecurityEvent).filter(OwnerSecurityEvent.created_at>=since,OwnerSecurityEvent.successful.is_(False))
    return {"failed_logins":login.count(),"registration_events":reg,"registration_total":q.count()}


class DashboardPolicyChange(ConfirmAction):
    policy: DashboardPolicy

@router.get("/streamers/{streamer_id}/dashboard-policy")
def read_dashboard_policy(streamer_id:int,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);tenant(db,streamer_id)
    return dashboard_policy(db,streamer_id).model_dump()

@router.post("/streamers/{streamer_id}/dashboard-policy")
def save_dashboard_policy(streamer_id:int,payload:DashboardPolicyChange,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);confirm(owner,payload)
    if db.query(Streamer).filter_by(id=streamer_id).with_for_update().first() is None: raise HTTPException(404,"Streamer not found")
    write_setting(db,streamer_id,'dashboard_policy',payload.policy.model_dump(mode='json'))
    audit(db,owner,'platform_dashboard_policy_updated','streamer',streamer_id)
    db.commit()
    return payload.policy.model_dump()


# Centralized owner operations; all targets are resolved server-side.
class MaintenanceChange(ConfirmAction):
    streamer_id: int | None
    enabled: bool

class CentralNoticeChange(ConfirmAction):
    streamer_id: int | None
    notice: Notice | None

from backend.app.services.service_policy import Feature

class FeatureChange(ConfirmAction):
    disabled_sections: list[Feature] = Field(max_length=7)


def operation_targets(db, streamer_id):
    q=db.query(Streamer)
    if streamer_id is not None: q=q.filter(Streamer.id==streamer_id)
    rows=q.order_by(Streamer.id).with_for_update().limit(1001).all()
    if streamer_id is not None and not rows: raise HTTPException(404,'Streamer not found')
    if len(rows)>1000: raise HTTPException(409,'Select individual streamers for this operation.')
    return rows

@router.get('/operations/targets')
def operation_directory(response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response)
    rows=db.query(Streamer).order_by(Streamer.id).all()
    return {'streamers':[{'id':r.id,'name':r.name,'slug':r.slug,'maintenance':dashboard_policy(db,r.id).maintenance} for r in rows]}

@router.post('/operations/maintenance')
def central_maintenance(payload:MaintenanceChange,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);confirm(owner,payload)
    changed=0
    for row in operation_targets(db,payload.streamer_id):
        policy=dashboard_policy(db,row.id)
        if policy.maintenance==payload.enabled: continue
        policy.maintenance=payload.enabled
        write_setting(db,row.id,'dashboard_policy',policy.model_dump(mode='json'))
        audit(db,owner,'platform_dashboard_maintenance_enabled' if payload.enabled else 'platform_dashboard_maintenance_disabled','streamer',row.id)
        changed+=1
    db.commit();return {'updated':changed}

@router.post('/operations/announcements')
def central_notice(payload:CentralNoticeChange,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);confirm(owner,payload)
    rows=operation_targets(db,payload.streamer_id)
    for row in rows:
        write_setting(db,row.id,'notice',payload.notice.model_dump(mode='json') if payload.notice else None)
        audit(db,owner,'platform_announcement_updated','streamer',row.id)
    db.commit();return {'updated':len(rows)}

@router.post('/streamers/{streamer_id}/dashboard-features')
def update_features(streamer_id:int,payload:FeatureChange,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);confirm(owner,payload);operation_targets(db,streamer_id)
    policy=dashboard_policy(db,streamer_id)
    policy.disabled_sections=list(dict.fromkeys(payload.disabled_sections))
    write_setting(db,streamer_id,'dashboard_policy',policy.model_dump(mode='json'))
    audit(db,owner,'platform_dashboard_policy_updated','streamer',streamer_id)
    db.commit();return policy.model_dump()

from backend.app.services.live_feature_policy import disabled_live_features, FEATURES as LIVE_FEATURES, KEY as LIVE_FEATURE_KEY
from typing import Literal

class LiveFeatureChange(ConfirmAction):
    disabled_sections: list[Literal['points-shop','slot-queue','giveaways','predictions','commands']] = Field(max_length=5)

@router.get('/streamers/{streamer_id}/live-features')
def get_live_features(streamer_id:int,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);tenant(db,streamer_id)
    return {'disabled_sections': sorted(disabled_live_features(db, streamer_id))}

@router.post('/streamers/{streamer_id}/live-features')
def set_live_features(streamer_id:int,payload:LiveFeatureChange,response:Response,owner:PlatformAccount=Depends(get_current_platform_account),db:Session=Depends(get_db)):
    private(response);confirm(owner,payload);operation_targets(db,streamer_id)
    value = sorted(set(payload.disabled_sections))
    write_setting(db,streamer_id,LIVE_FEATURE_KEY,value)
    audit(db,owner,'platform_live_features_updated','streamer',streamer_id)
    db.commit()
    return {'disabled_sections': value}


# Giveaway configuration is private to platform accounts, never tenant dashboards.
from typing import Literal
from backend.app.services import giveaway_engine as engine
from backend.app.models.giveaway import Giveaway

class GiveawayEngineConfig(ConfirmAction):
    mode: Literal["secure_sample_v1", "fisher_yates_v1", "hash_rank_v1", "rotation_v1", "inherit"]

class GiveawayDefaultConfig(ConfirmAction):
    mode: Literal["secure_sample_v1", "fisher_yates_v1", "hash_rank_v1", "rotation_v1"]

@router.get("/giveaway-engine/default")
def read_giveaway_default(response: Response,
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response)
    return {"mode":engine.platform_mode(db)}

@router.post("/giveaway-engine/default")
def save_giveaway_default(payload: GiveawayDefaultConfig, response: Response,
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); confirm(owner,payload); engine.lock_platform_default(db)
    old=engine.platform_mode(db)
    if old != payload.mode:
        record_audit_log(db,action=engine.DEFAULT_EVENT,actor_platform_account_id=owner.id,
            actor_role="platform_owner",target_type="giveaway_engine",target_id="default",source="platform",
            before_data={"mode":old},after_data={"mode":payload.mode})
    db.commit()
    return {"mode":payload.mode}


def engine_view(db, streamer_id):
    queue, locked = engine.queue_state(db, streamer_id)
    return {"mode":engine.configured_mode(db,streamer_id), "effective_mode":engine.mode(db,streamer_id),
            "platform_default":engine.platform_mode(db),"active":queue is not None,
            "configuration_locked":locked,"active_algorithm":engine.pinned(db,streamer_id,queue.id) if queue else None}

@router.get("/streamers/{streamer_id}/giveaway-engine")
def read_giveaway_engine(streamer_id: int, response: Response,
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); tenant(db, streamer_id)
    return engine_view(db, streamer_id)

@router.post("/streamers/{streamer_id}/giveaway-engine")
def save_giveaway_engine(streamer_id: int, payload: GiveawayEngineConfig, response: Response,
    owner: PlatformAccount = Depends(get_current_platform_account), db: Session = Depends(get_db)):
    private(response); confirm(owner, payload)
    if engine.lock_streamer(db, streamer_id) is None:
        raise HTTPException(404, "Streamer not found")
    queue, locked=engine.queue_state(db,streamer_id)
    if locked:
        raise HTTPException(409, "Pause entries and clear the queue before changing its engine.")
    old = engine.configured_mode(db, streamer_id)
    if old != payload.mode:
        engine.store(db, streamer_id, "mode", payload.mode)
        if queue:
            engine.pin(db,streamer_id,queue.id)
        record_audit_log(db, action="platform_giveaway_engine_changed", actor_platform_account_id=owner.id,
            actor_role="platform_owner", target_type="streamer", target_id=streamer_id, source="platform",
            before_data={"mode": old}, after_data={"mode": payload.mode})
    db.commit()
    return engine_view(db,streamer_id)
