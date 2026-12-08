"""Streamer dashboard CRUD for custom Kick commands and timed messages."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.app.database.dependencies import get_db
from backend.app.api.auth_dependencies import get_current_dashboard_user, require_roles
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.chat_command import ChatCommand
from backend.app.models.streamer import Streamer
from backend.app.core.config import get_settings
from backend.app.services.public_shop import public_shop_url
from backend.app.services.custom_chat_commands import normalized_name, validate_command
from backend.app.services.audit_service import record_audit_log
from backend.app.services.builtin_chat_commands import (
    SPECS, load_builtin_commands, validate_builtin, save_builtin, pack_builtin,
    lock_command_namespace,
)

router = APIRouter(prefix='/dashboard/chat-commands', tags=['Custom Kick Commands'])

class CommandInput(BaseModel):
    name: str = Field(min_length=1,max_length=50)
    aliases: list[str] = Field(default_factory=list,max_length=8)
    response: str = Field(min_length=1,max_length=500)
    description: str = Field(default='',max_length=255)
    permission: str = 'viewer'
    cooldown_seconds: int = Field(default=5,ge=0,le=3600)
    enabled: bool = True
    timer_minutes: int = Field(default=0,ge=0,le=1440)
    timer_seconds: int | None = Field(default=None,ge=0,le=86400)

def pack(c):
    return {'id':c.id,'name':c.name,'aliases':c.aliases or [],'response':c.response or '',
            'description':c.description or '', 'permission':c.permission,'cooldown_seconds':c.cooldown_seconds,
            'enabled':c.enabled,'timer_minutes':(c.options or {}).get('timer_minutes',0),
            'timer_seconds':(c.options or {}).get('timer_seconds', (c.options or {}).get('timer_minutes',0)*60)}

class BuiltinCommandInput(BaseModel):
    name: str = Field(min_length=1,max_length=50)
    aliases: list[str] = Field(default_factory=list,max_length=8)
    response: str = Field(default='',max_length=500)
    permission: str = 'viewer'
    cooldown_seconds: int = Field(default=0,ge=0,le=3600,strict=True)
    enabled: bool = True


def pack_for_account(config, account, db):
    packed = pack_builtin(config, account.role)
    if config['key'] == 'shop':
        streamer = db.get(Streamer, account.streamer_id)
        packed['shop_url'] = public_shop_url(get_settings(), streamer.slug) if streamer else None
    return packed


@router.get('/built-ins')
def list_builtins(account: DashboardAccount = Depends(get_current_dashboard_user),db: Session=Depends(get_db)):
    return {'commands': [pack_for_account(c, account, db) for c in load_builtin_commands(db, account.streamer_id).values()]}


@router.put('/built-ins/{command_key}')
def update_builtin(command_key: str,data: BuiltinCommandInput,
                   account: DashboardAccount = Depends(require_roles('owner', 'moderator')),
                   db: Session = Depends(get_db)):
    if command_key not in SPECS:
        raise HTTPException(404,'Built-in command not found.')
    # Existing primary slot trigger and enable settings are owner/admin-only.
    # Do not grant a moderator those rights through the Commands tab.
    if command_key == 'slot' and account.role != 'owner':
        raise HTTPException(403,'Only the streamer owner can edit the slot command here.')
    try:
        lock_command_namespace(db, account.streamer_id)
        before = load_builtin_commands(db, account.streamer_id)[command_key]
        config = validate_builtin(db, account.streamer_id, command_key, data.model_dump())
        save_builtin(db, account.streamer_id, command_key, config)
        # Keep first saves, all real changes and slot-setting audits. Suppress
        # only identical repeat saves of an already configured non-slot command.
        if command_key == 'slot' or not before['configured'] or any(before.get(k) != v for k, v in config.items()):
            record_audit_log(db,streamer_id=account.streamer_id,action='builtin_chat_command_updated',
                             actor_role=account.role,target_type='builtin_chat_command',target_id=command_key,
                             before_data=before,after_data=config,source='dashboard')
        db.commit()
        return {'command': pack_for_account(load_builtin_commands(db, account.streamer_id)[command_key], account, db)}
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400,str(exc)) from exc


@router.get('')
def list_commands(account: DashboardAccount = Depends(get_current_dashboard_user),db: Session=Depends(get_db)):
    records=db.query(ChatCommand).filter(ChatCommand.streamer_id==account.streamer_id).order_by(ChatCommand.id.desc()).all()
    return {'commands':[pack(c) for c in records]}

def apply_input(db,streamer_id,record,data):
    if data.permission not in {'viewer','moderator','broadcaster'}:
        raise HTTPException(400,'Invalid permission.')
    try:
        name,aliases=validate_command(db,streamer_id,data.name,data.aliases,record.id if record else None)
    except ValueError as e: raise HTTPException(400,str(e)) from e
    if record is None: record=ChatCommand(streamer_id=streamer_id)
    record.name=name;record.aliases=aliases;record.response=data.response.strip()
    if not record.response: raise HTTPException(400,'Response cannot be blank.')
    record.description=data.description.strip();record.permission=data.permission
    record.cooldown_seconds=data.cooldown_seconds;record.enabled=data.enabled
    seconds = data.timer_seconds if data.timer_seconds is not None else data.timer_minutes * 60
    if 0 < seconds < 30: raise HTTPException(422,'Timer interval must be at least 30 seconds.')
    record.options={**(record.options or {}),'timer_minutes':seconds//60,'timer_seconds':seconds}
    return record

@router.post('')
def create(data: CommandInput,account:DashboardAccount=Depends(require_roles("owner", "moderator")),db:Session=Depends(get_db)):
    lock_command_namespace(db, account.streamer_id)
    c=apply_input(db,account.streamer_id,None,data)
    db.add(c);db.flush()
    record_audit_log(db,streamer_id=account.streamer_id,action='chat_command_created',actor_role=account.role,target_type='chat_command',target_id=c.id,source='dashboard')
    db.commit();db.refresh(c)
    return {'command':pack(c)}

@router.put('/{command_id}')
def update(command_id:int,data:CommandInput,account:DashboardAccount=Depends(require_roles("owner", "moderator")),db:Session=Depends(get_db)):
    lock_command_namespace(db, account.streamer_id)
    c=db.query(ChatCommand).filter(ChatCommand.id==command_id,ChatCommand.streamer_id==account.streamer_id).first()
    if not c: raise HTTPException(404,'Command not found.')
    c=apply_input(db,account.streamer_id,c,data)
    record_audit_log(db,streamer_id=account.streamer_id,action='chat_command_updated',actor_role=account.role,target_type='chat_command',target_id=c.id,source='dashboard')
    db.commit();db.refresh(c)
    return {'command':pack(c)}

@router.delete('/{command_id}')
def delete(command_id:int,account:DashboardAccount=Depends(require_roles("owner", "moderator")),db:Session=Depends(get_db)):
    lock_command_namespace(db, account.streamer_id)
    c=db.query(ChatCommand).filter(ChatCommand.id==command_id,ChatCommand.streamer_id==account.streamer_id).first()
    if not c: raise HTTPException(404,'Command not found.')
    record_audit_log(db,streamer_id=account.streamer_id,action='chat_command_deleted',actor_role=account.role,target_type='chat_command',target_id=c.id,source='dashboard')
    db.delete(c);db.commit()
    return {'success':True}
