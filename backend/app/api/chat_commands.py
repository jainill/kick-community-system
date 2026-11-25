"""Streamer dashboard CRUD for custom Kick commands and timed messages."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.app.database.dependencies import get_db
from backend.app.api.auth_dependencies import get_current_dashboard_user, require_owner_or_admin
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.chat_command import ChatCommand
from backend.app.services.custom_chat_commands import normalized_name, validate_command
from backend.app.services.audit_service import record_audit_log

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

def pack(c):
    return {'id':c.id,'name':c.name,'aliases':c.aliases or [],'response':c.response or '',
            'description':c.description or '', 'permission':c.permission,'cooldown_seconds':c.cooldown_seconds,
            'enabled':c.enabled,'timer_minutes':(c.options or {}).get('timer_minutes',0)}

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
    record.options={**(record.options or {}),'timer_minutes':data.timer_minutes}
    return record

@router.post('')
def create(data: CommandInput,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    c=apply_input(db,account.streamer_id,None,data)
    db.add(c);db.flush()
    record_audit_log(db,streamer_id=account.streamer_id,action='chat_command_created',actor_role=account.role,target_type='chat_command',target_id=c.id,source='dashboard')
    db.commit();db.refresh(c)
    return {'command':pack(c)}

@router.put('/{command_id}')
def update(command_id:int,data:CommandInput,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    c=db.query(ChatCommand).filter(ChatCommand.id==command_id,ChatCommand.streamer_id==account.streamer_id).first()
    if not c: raise HTTPException(404,'Command not found.')
    c=apply_input(db,account.streamer_id,c,data)
    record_audit_log(db,streamer_id=account.streamer_id,action='chat_command_updated',actor_role=account.role,target_type='chat_command',target_id=c.id,source='dashboard')
    db.commit();db.refresh(c)
    return {'command':pack(c)}

@router.delete('/{command_id}')
def delete(command_id:int,account:DashboardAccount=Depends(require_owner_or_admin),db:Session=Depends(get_db)):
    c=db.query(ChatCommand).filter(ChatCommand.id==command_id,ChatCommand.streamer_id==account.streamer_id).first()
    if not c: raise HTTPException(404,'Command not found.')
    record_audit_log(db,streamer_id=account.streamer_id,action='chat_command_deleted',actor_role=account.role,target_type='chat_command',target_id=c.id,source='dashboard')
    db.delete(c);db.commit()
    return {'success':True}
