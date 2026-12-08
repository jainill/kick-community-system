"""Opt-in expiration enforcement and dashboard-only entitlements."""
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from fastapi import HTTPException
from backend.app.models.streamer import Streamer
from backend.app.models.system_setting import SystemSetting
from backend.app.models.dashboard_session import DashboardSession
from backend.app.services.platform_operations import CATEGORY, plan_status, read_setting
from backend.app.services.audit_service import record_audit_log
from backend.app.api.staff_permissions import resolved_permissions, tab_for_path

Feature = Literal['giveaways','points-shop','slot-queue','bonus-hunts','predictions','tournaments','commands']
FEATURES = ('giveaways','points-shop','slot-queue','bonus-hunts','predictions','tournaments','commands')
class DashboardPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    disabled_sections: list[Feature] = Field(default_factory=list,max_length=7)
    maintenance: bool = False
    @field_validator('disabled_sections')
    @classmethod
    def unique(cls, value):
        return list(dict.fromkeys(value))

def dashboard_policy(db, streamer_id):
    return DashboardPolicy.model_validate(read_setting(db, streamer_id, 'dashboard_policy') or {})

def effective_permissions(db, account):
    disabled = dashboard_policy(db, account.streamer_id).disabled_sections
    return [tab for tab in resolved_permissions(account) if tab not in disabled]

def enforce_dashboard_policy(db, streamer_id, path):
    policy=dashboard_policy(db, streamer_id)
    if policy.maintenance:
        raise HTTPException(503, 'Dashboard temporarily unavailable for maintenance.')
    tab = "predictions" if path == "/bonus-hunts/prediction-settings" else tab_for_path(path)
    if tab in policy.disabled_sections:
        raise HTTPException(403, 'This dashboard section is unavailable.')
    # Configuration transfer also changes commands, economy and shop settings.
    if policy.disabled_sections and (path == '/dashboard/onboarding/configuration' or path.startswith('/dashboard/onboarding/configuration/')):
        raise HTTPException(403, 'Configuration transfer is unavailable while dashboard features are restricted.')

def expiration_enforced(db, streamer_id, now=None):
    plan=plan_status(db, streamer_id, now)
    return plan['auto_suspend'] and plan['expired']

def suspend_expired_streamer(db, streamer, now=None):
    """Caller must hold the streamer row lock; return whether state changed."""
    now=now or datetime.now(timezone.utc)
    if not streamer.is_active or not expiration_enforced(db, streamer.id, now):
        return False
    streamer.is_active=False
    db.query(DashboardSession).filter_by(streamer_id=streamer.id,revoked_at=None).update({DashboardSession.revoked_at:now},synchronize_session=False)
    # Private owner audit (no tenant-visible payload or fabricated actor).
    record_audit_log(db,action='platform_service_expired',target_type='streamer',target_id=streamer.id,source='platform_expiry')
    return True

def enforce_expirations(db, now=None):
    now=now or datetime.now(timezone.utc)
    ids=[r[0] for r in db.query(SystemSetting.streamer_id).filter_by(category=CATEGORY,key='plan').order_by(SystemSetting.streamer_id).all()]
    # Commit independently to avoid holding all tenant locks at once.
    changed=0
    for streamer_id in ids:
        try:
            row=db.query(Streamer).filter_by(id=streamer_id).with_for_update().populate_existing().first()
            if row is not None and suspend_expired_streamer(db,row,now): changed+=1
            db.commit()
        except Exception:
            db.rollback()
            raise
    return changed
