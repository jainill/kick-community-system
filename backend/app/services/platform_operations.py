"""Restricted service administration. Never return raw errors, credentials or paths."""
from datetime import datetime, timezone
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from backend.app.models.system_setting import SystemSetting
from backend.app.models.streamer import Streamer

CATEGORY = 'platform_control_private_v1'

class ServicePlan(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(default='',max_length=80)
    expires_at: datetime | None = None
    auto_suspend: bool = False

    @field_validator('expires_at')
    @classmethod
    def aware(cls, value):
        if value is not None and value.utcoffset() is None:
            raise ValueError('Expiration requires a timezone.')
        return value.astimezone(timezone.utc) if value else None

class Notice(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=1,max_length=100)
    message: str = Field(min_length=1,max_length=1000)
    starts_at: datetime
    ends_at: datetime

    @model_validator(mode='after')
    def check_window(self):
        if self.starts_at.utcoffset() is None or self.ends_at.utcoffset() is None or self.ends_at <= self.starts_at:
            raise ValueError('Use timezone-aware dates and an end after the start.')
        if not self.title.strip() or not self.message.strip():
            raise ValueError('Notice cannot be blank.')
        return self

def read_setting(db, streamer_id, key):
    row=db.query(SystemSetting).filter_by(streamer_id=streamer_id,category=CATEGORY,key=key).first()
    return row.value if row else None

def write_setting(db, streamer_id, key, value):
    # Callers serialize changes under a streamer row lock.
    row=db.query(SystemSetting).filter_by(streamer_id=streamer_id,category=CATEGORY,key=key).first()
    if row is None:
        db.add(SystemSetting(streamer_id=streamer_id,category=CATEGORY,key=key,value=value))
    else:
        row.value=value

def plan_status(db, streamer_id, now=None):
    now=now or datetime.now(timezone.utc)
    plan=ServicePlan.model_validate(read_setting(db,streamer_id,'plan') or {})
    return {**plan.model_dump(mode='json'),'expired':bool(plan.expires_at and plan.expires_at<=now)}

def active_notice(db, streamer_id, now=None):
    now=now or datetime.now(timezone.utc)
    value=read_setting(db,streamer_id,'notice')
    if not value: return None
    notice=Notice.model_validate(value)
    if notice.starts_at<=now<notice.ends_at:
        return notice.model_dump(mode='json')
    return None

def list_backups(root: Path):
    # Read-only catalog of known .dump archives, no downloads or arbitrary path input.
    if not root.is_dir() or root.is_symlink(): return []
    result=[]
    for folder in root.iterdir():
        if not folder.is_dir() or folder.is_symlink() or not (folder.name.startswith('batch') or folder.name=='database'):
            continue
        for file in folder.glob('*.dump'):
            if file.is_symlink() or not file.is_file(): continue
            try: stat=file.stat()
            except OSError: continue
            if stat.st_size<=0: continue
            result.append({'archive':file.name,'batch':folder.name,'bytes':stat.st_size,'modified_at':datetime.fromtimestamp(stat.st_mtime,timezone.utc).isoformat()})
    return sorted(result,key=lambda r:r['modified_at'],reverse=True)[:100]
