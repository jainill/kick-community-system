from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from backend.app.api.auth_dependencies import require_owner
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.services.config_transfer import preview_token, lock_command_namespace
from backend.app.services.config_transfer_extended import ExtendedTransfer as Transfer, extended_snapshot as snapshot, extended_merge as apply_merge, extended_changes as changes
from backend.app.services.audit_service import record_audit_log

router = APIRouter(prefix='/dashboard/onboarding/configuration', tags=['Configuration transfer'])
LIMIT = 1024 * 1024

class ApplyRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    configuration: Transfer
    preview_token: str
    confirmation: str

async def parse(request, model):
    body = bytearray()
    async for chunk in request.stream():
        if len(body)+len(chunk)>LIMIT:
            raise HTTPException(413,'Configuration exceeds 1 MB.')
        body.extend(chunk)
    try:
        return model.model_validate_json(body)
    except ValidationError:
        raise HTTPException(422,'Invalid configuration schema or values.') from None

@router.post('/export')
def export(response: Response, account: DashboardAccount=Depends(require_owner), db: Session=Depends(get_db)):
    try:
        lock_command_namespace(db,account.streamer_id)
        data=snapshot(db,account.streamer_id)
        if len(data.model_dump_json().encode()) > LIMIT - 4096:
            raise HTTPException(409,'Configuration exceeds supported transfer size.')
    except ValidationError:
        raise HTTPException(409,'Existing configuration is outside supported export limits.') from None
    record_audit_log(db,streamer_id=account.streamer_id,action='configuration_export',actor_role=account.role,target_type='configuration',after_data={'dashboard_account_id':account.id,'schema_version':2},source='dashboard')
    db.commit()
    response.headers['Cache-Control']='no-store'
    return data.model_dump()

@router.post('/preview')
async def preview(request: Request, response: Response, account: DashboardAccount=Depends(require_owner), db: Session=Depends(get_db)):
    incoming=await parse(request,Transfer)
    tenant=account.streamer_id
    try:
        lock_command_namespace(db,tenant)
        before=snapshot(db,tenant)
        with db.begin_nested() as trial:
            apply_merge(db,tenant,incoming)
            after=snapshot(db,tenant)
            trial.rollback()
        response.headers['Cache-Control']='no-store'
        return {'preview_token':preview_token(tenant,before,incoming),'changes':changes(before,after),'before':before.model_dump(),'after':after.model_dump()}
    except (ValueError,IntegrityError,HTTPException):
        raise HTTPException(422,'Configuration conflicts with existing commands or contains unsupported values.') from None
    finally:
        db.rollback()

@router.post('/apply')
async def apply(request: Request, account: DashboardAccount=Depends(require_owner), db: Session=Depends(get_db)):
    payload=await parse(request,ApplyRequest)
    if payload.confirmation!='IMPORT':
        raise HTTPException(400,'Explicit IMPORT confirmation required.')
    tenant=account.streamer_id
    try:
        lock_command_namespace(db,tenant)
        before=snapshot(db,tenant)
        if preview_token(tenant,before,payload.configuration)!=payload.preview_token:
            raise HTTPException(409,'Configuration changed. Preview again before applying.')
        apply_merge(db,tenant,payload.configuration)
        summary=changes(before,snapshot(db,tenant))
        record_audit_log(db,streamer_id=tenant,action='configuration_import',actor_role=account.role,target_type='configuration',after_data={'dashboard_account_id':account.id,'schema_version':2,**summary},source='dashboard')
        db.commit()
        return {'success':True,'changes':summary}
    except HTTPException:
        db.rollback(); raise
    except (ValueError,IntegrityError):
        db.rollback(); raise HTTPException(422,'Configuration could not be applied; no changes saved.') from None
