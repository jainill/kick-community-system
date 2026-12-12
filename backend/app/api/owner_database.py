"""Restricted, allowlisted platform owner database tools. Never expose raw secrets."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import shutil
import subprocess
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import String, cast, func, inspect, or_, select, text
from sqlalchemy.orm import Session, aliased
from pydantic import BaseModel, Field
from hashlib import sha256
from ipaddress import ip_address, ip_network
from backend.app.services.community_registration import reveal_registration_ip
from backend.app.services.registration_indicators import discord_metadata
from backend.app.api.platform_auth_dependencies import get_current_platform_account
from backend.app.api.owner_control import audit, ConfirmAction
from backend.app.core.config import get_settings, BASE_DIR
from backend.app.database.dependencies import get_db
from backend.app.database.base import Base
from backend.app.models.platform_account import PlatformAccount
from backend.app.models.audit_log import AuditLog
from backend.app.models.user import User
from backend.app.models.dashboard_session import DashboardSession
from backend.app.models.platform_session import PlatformSession
from backend.app.models.community_registration import CommunityRegistrationEvent, CommunityRegistrationSession
from backend.app.services.owner_security import cutoff
from backend.app.services.password_service import verify_password
from backend.app.services.platform_operations import list_backups

router=APIRouter(prefix='/platform/database',tags=['Owner database'],dependencies=[Depends(get_current_platform_account)])
# Explicit allowlist; no generic reflection of values, JSON, password hashes, tokens, IPs or fingerprints.
SAFE={
    'streamers': 'id name slug is_active created_at',
    'users': 'id streamer_id discord_id kick_username rainbet_username status role created_at',
    'dashboard_accounts': 'id streamer_id username role is_active created_at',
    'giveaways': 'id streamer_id keyword is_active created_at ended_at',
    'points_accounts': 'id streamer_id user_id balance lifetime_earned lifetime_spent updated_at',
    'points_transactions': 'id streamer_id user_id amount transaction_type created_at',
    'shop_items': 'id streamer_id name price inventory enabled created_at',
    'shop_purchases': 'id streamer_id user_id shop_item_id quantity total_price status purchased_at',
    'slot_requests': 'id streamer_id user_id slot_name status created_at completed_at',
    'audit_logs': 'id streamer_id action target_type source created_at',
}

@router.get('/overview')
def overview(db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    conn=db.connection(); inspector=inspect(conn)
    names=inspector.get_table_names(schema='public')
    tables=[]
    stats={r['relname']:r for r in db.execute(text("SELECT relname, n_live_tup AS estimated_rows, pg_total_relation_size(relid) AS bytes FROM pg_stat_user_tables WHERE schemaname='public'")).mappings()}
    for name in sorted(names):
        columns=inspector.get_columns(name,schema='public')
        stat=stats.get(name,{})
        tables.append({'name':name,'columns':len(columns),'browse':name in SAFE,'estimated_rows':stat.get('estimated_rows',0),'bytes':stat.get('bytes',0)})
    size=db.execute(text('SELECT pg_database_size(current_database())')).scalar_one()
    version=db.execute(text('SELECT version_num FROM alembic_version')).scalars().all()
    return {'status':'connected','bytes':size,'migration':version,'tables':tables,'archives':list_backups(BASE_DIR/'backups')}

@router.get('/schema/{name}')
def schema(name:str,db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    inspector=inspect(db.connection())
    if name not in inspector.get_table_names(schema='public'): raise HTTPException(404,'Table unavailable.')
    cols=[{'name':c['name'],'type':str(c['type']),'nullable':c['nullable'],'browsable':c['name'] in SAFE.get(name,'').split()} for c in inspector.get_columns(name,schema='public')]
    links=[{'columns':', '.join(fk['constrained_columns']),'target':fk['referred_table'],'target_columns':', '.join(fk['referred_columns'])} for fk in inspector.get_foreign_keys(name,schema='public')]
    return {'columns':cols,'relationships':links}

@router.get('/records/{name}')
def records(name:str, offset:int=Query(0,ge=0,le=1000000), limit:int=Query(50,ge=1,le=100),
    streamer_id:int|None=Query(None,ge=1), search:str=Query('',max_length=100),
    sort:str=Query('id',max_length=40), desc:bool=False,
    db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    if name not in SAFE: raise HTTPException(404,'Record browsing is not available for this table.')
    table=Base.metadata.tables[name]; fields=SAFE[name].split()
    cols=[table.c[k] for k in fields if k in table.c]
    if sort not in [c.name for c in cols]: raise HTTPException(400,'Unsupported sort field.')
    conditions=[]
    if streamer_id is not None:
        if 'streamer_id' not in table.c: raise HTTPException(400,'Table is not tenant scoped.')
        conditions.append(table.c.streamer_id==streamer_id)
    if search.strip():
        conditions.append(or_(*(cast(c,String).icontains(search.strip(),autoescape=True) for c in cols)))
    query=select(*cols).where(*conditions)
    total=db.execute(select(func.count()).select_from(table).where(*conditions)).scalar_one()
    ordered=query.order_by(table.c[sort].desc() if desc else table.c[sort].asc(),table.c.id.asc())
    rows=[dict(row) for row in db.execute(ordered.offset(offset).limit(limit)).mappings()]
    audit(db,owner,'platform_database_records_viewed','database_table',name);db.commit()
    return {'total':total,'columns':[c.name for c in cols],'records':rows}

REGISTRATION_TYPES=('registration_completed','duplicate_details')


def recent_event(db,streamer_id,member_id):
    E=CommunityRegistrationEvent
    return db.query(E).filter(E.streamer_id==streamer_id,E.user_id==member_id,E.event_type.in_(REGISTRATION_TYPES)).order_by(E.id.desc()).first()


def private_member(db,streamer_id,member_id):
    member=db.query(User).filter(User.id==member_id,User.streamer_id==streamer_id,User.status!='deleted').first()
    if not member: raise HTTPException(404,'Member unavailable.')
    return member


def display_reference(value,kind):
    # Domain-separated display reference, never the cookie or stored matching digest.
    return kind+'-'+sha256(('sv-owner-display-v1:'+kind+':'+value).encode()).hexdigest()[:16] if value else None


@router.get('/intelligence')
def intelligence(streamer_id:int=Query(...,ge=1),offset:int=Query(0,ge=0,le=1000000),limit:int=Query(50,ge=1,le=100),
    db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account),search:str=''):
    if len(search)>100: raise HTTPException(400,'Search is too long.')
    E=CommunityRegistrationEvent; other=aliased(E); member=aliased(User)
    latest=select(func.max(other.id)).where(other.streamer_id==User.streamer_id,other.user_id==User.id,other.event_type.in_(REGISTRATION_TYPES)).correlate(User).scalar_subquery()
    def matches(column):
        return select(func.count(func.distinct(other.user_id))).select_from(other).join(member,member.id==other.user_id).where(
            other.streamer_id==E.streamer_id,member.streamer_id==E.streamer_id,member.status!='deleted',
            other.event_type.in_(REGISTRATION_TYPES),other.user_id!=E.user_id,getattr(other,column)==getattr(E,column),getattr(E,column).is_not(None)).correlate(E).scalar_subquery()
    q=db.query(E.id,User.id.label('member_id'),User.kick_username,User.rainbet_username,User.discord_id,User.created_at,E.device_category,E.security_metadata,
        matches('browser_match').label('browser_matches'),matches('network_match').label('network_matches')).select_from(User).outerjoin(E,E.id==latest).filter(User.streamer_id==streamer_id,User.status!='deleted')
    if search.strip(): q=q.filter(or_(*(field.icontains(search.strip(),autoescape=True) for field in (User.kick_username,User.rainbet_username,User.discord_id))))
    total=q.count();rows=[]
    for record in q.order_by(User.id.desc()).offset(offset).limit(limit).all():
        row=dict(record._mapping); meta=row.pop('security_metadata') or {}
        row.update(operating_system=meta.get('operating_system'),browser=meta.get('browser'))
        rows.append(row)
    audit(db,owner,'platform_community_intelligence_viewed','streamer',streamer_id);db.commit()
    return {'total':total,'records':rows,'retention_days':None,'retention_policy':'until_member_removal'}


@router.get('/intelligence/members/{member_id}')
def member_details(member_id:int,response:Response,streamer_id:int=Query(...,ge=1),db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    response.headers['Cache-Control']='no-store'
    user=private_member(db,streamer_id,member_id);event=recent_event(db,streamer_id,member_id)
    metadata=event.security_metadata or {} if event else {}
    # Explicit allowlist, no raw UA, token, hash, cookie, or unrelated metadata.
    keys=('operating_system','os_version_reported','browser','browser_major_version','browser_type','discord_username','discord_server_joined_at','registration_links_last_30_minutes','network_check')
    details={key:metadata.get(key) for key in keys}
    details.update(discord_metadata(user.discord_id,None))
    ip=reveal_registration_ip(event.encrypted_ip,get_settings()) if event and event.encrypted_ip else None
    parsed=ip_address(ip) if ip else None
    E=CommunityRegistrationEvent
    archives=db.query(User).filter(User.streamer_id==streamer_id,User.archived_discord_id==user.discord_id,User.status=='deleted').order_by(User.archived_at.desc()).limit(100).all()
    notes=db.query(E).filter(E.streamer_id==streamer_id,E.user_id==member_id,E.event_type=='owner_note').order_by(E.id.desc()).limit(100).all()
    details.update(member_id=user.id,kick_username=user.kick_username,rainbet_username=user.rainbet_username,discord_id=user.discord_id,status=user.status,registered_at=user.created_at,
        device_category=event.device_category if event else None,metadata_recorded_at=event.created_at if event else None,
        browser_reference=display_reference(event.browser_match,'BR') if event else None,network_reference=display_reference(event.network_match,'NET') if event else None,
        ip_masked=str(ip_network(f'{ip}/{24 if parsed.version==4 else 48}',strict=False)) if parsed else None,ip_version=f'IPv{parsed.version}' if parsed else None,
        ip_reveal_available=bool(parsed),event_type=event.event_type if event else None,
        history=[{'kick_username':r.kick_username,'rainbet_username':r.rainbet_username,'registered_at':r.created_at,'removed_at':r.archived_at} for r in archives],
        notes=[{'id':r.id,'created_at':r.created_at,'note':(r.security_metadata or {}).get('note','')} for r in notes])
    audit(db,owner,'platform_community_intelligence_member_viewed','user',member_id);db.commit();return details


@router.post('/intelligence/members/{member_id}/reveal-ip')
def reveal_member_ip(member_id:int,payload:ConfirmAction,response:Response,streamer_id:int=Query(...,ge=1),db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    response.headers['Cache-Control']='no-store';private_member(db,streamer_id,member_id)
    reauthenticate(db,owner,payload);event=recent_event(db,streamer_id,member_id)
    ip=reveal_registration_ip(event.encrypted_ip,get_settings()) if event and event.encrypted_ip else None
    audit(db,owner,'platform_community_intelligence_ip_revealed','user',member_id);db.commit()
    return {'ip':ip}


class InvestigationNote(BaseModel):
    note:str=Field(min_length=1,max_length=1000)


@router.post('/intelligence/members/{member_id}/notes')
def add_member_note(member_id:int,payload:InvestigationNote,response:Response,streamer_id:int=Query(...,ge=1),db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    response.headers['Cache-Control']='no-store'
    if not db.query(User.id).filter(User.id==member_id,User.streamer_id==streamer_id,User.status!='deleted').with_for_update().first(): raise HTTPException(404,'Member unavailable.')
    note=payload.note.strip()
    if not note: raise HTTPException(400,'Enter a note.')
    E=CommunityRegistrationEvent
    if db.query(E).filter(E.streamer_id==streamer_id,E.user_id==member_id,E.event_type=='owner_note').count()>=100: raise HTTPException(429,'Member note limit reached.')
    db.add(E(streamer_id=streamer_id,user_id=member_id,event_type='owner_note',security_metadata={'note':note},created_at=datetime.now(timezone.utc)))
    audit(db,owner,'platform_community_intelligence_note_added','user',member_id);db.commit();return {'success':True}


@router.get('/intelligence/{event_id}/matches')
def match_details(event_id:int,streamer_id:int=Query(...,ge=1),db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    E=CommunityRegistrationEvent
    selected=db.query(E).join(User,User.id==E.user_id).filter(E.id==event_id,E.streamer_id==streamer_id,User.streamer_id==streamer_id,User.status!='deleted',E.event_type.in_(REGISTRATION_TYPES)).first()
    if not selected: raise HTTPException(404,'Registration event unavailable.')
    predicates=[]
    for name in ('browser_match','network_match'):
        value=getattr(selected,name)
        if value: predicates.append(getattr(E,name)==value)
    output=[]
    if predicates:
        rows=db.query(E,User).join(User,User.id==E.user_id).filter(E.streamer_id==streamer_id,User.streamer_id==streamer_id,User.status!='deleted',E.user_id!=selected.user_id,E.event_type.in_(REGISTRATION_TYPES),or_(*predicates)).order_by(E.id.desc()).limit(100).all()
        for event,user in rows:
            output.append({'member_id':user.id,'kick_username':user.kick_username,'rainbet_username':user.rainbet_username,'discord_id':user.discord_id,'created_at':event.created_at,'browser_match':bool(selected.browser_match and selected.browser_match==event.browser_match),'network_match':bool(selected.network_match and selected.network_match==event.network_match)})
    audit(db,owner,'platform_community_intelligence_compared','streamer',streamer_id);db.commit()
    return {'records':output,'limit':100}


def reauthenticate(db,owner,payload):
    # Serialize sensitive actions and rate-limit failures using durable audit records.
    account=db.query(PlatformAccount).filter_by(id=owner.id,is_active=True).with_for_update().populate_existing().first()
    if not account: raise HTTPException(403,'Owner verification failed.')
    failures=db.query(AuditLog).filter(AuditLog.actor_platform_account_id==owner.id,AuditLog.action=='platform_database_reauth_failed',AuditLog.created_at>datetime.now(timezone.utc)-timedelta(minutes=5)).count()
    if failures>=5: raise HTTPException(429,'Try again later.')
    if not verify_password(payload.password,account.password_hash):
        audit(db,owner,'platform_database_reauth_failed','database',None);db.commit()
        raise HTTPException(403,'Owner verification failed.')

@router.post('/maintenance/expired-registration')
def purge_expired(payload:ConfirmAction,db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    reauthenticate(db,owner,payload)
    from backend.app.services.community_registration import purge_registration_records
    result=purge_registration_records(db)
    audit(db,owner,'platform_database_registration_retention','database',None);db.commit()
    return result

@router.post('/maintenance/expired-dashboard-sessions')
def purge_sessions(payload:ConfirmAction,db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    reauthenticate(db,owner,payload)
    # Keep recent expired sessions for incident review; remove only long-expired rows.
    since=cutoff()
    dashboard=db.query(DashboardSession).filter(DashboardSession.expires_at<since).delete(synchronize_session=False)
    platform=db.query(PlatformSession).filter(PlatformSession.expires_at<since).delete(synchronize_session=False)
    audit(db,owner,'platform_database_expired_sessions_removed','database',None);db.commit()
    return {'dashboard_removed':dashboard,'platform_removed':platform}

@router.get('/integrity')
def integrity(db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    # SQLAlchemy uses only known metadata; compare tenant keys for actual foreign keys.
    from sqlalchemy import and_
    results=[]
    for table in Base.metadata.sorted_tables:
        if 'streamer_id' not in table.c: continue
        for fk in table.foreign_key_constraints:
            target=fk.referred_table
            if 'streamer_id' not in target.c: continue
            a=table.alias('a');b=target.alias('b')
            join=and_(*(a.c[e.parent.name]==b.c[e.column.name] for e in fk.elements))
            count=db.execute(select(func.count()).select_from(a.join(b,join)).where(a.c.streamer_id!=b.c.streamer_id)).scalar_one()
            results.append({'source':table.name,'target':target.name,'mismatches':count})
    audit(db,owner,'platform_database_integrity_checked','database',None);db.commit()
    return {'relationships':results,'mismatches':sum(r['mismatches'] for r in results)}

@router.post('/backups')
def create_backup(payload:ConfirmAction,db:Session=Depends(get_db),owner:PlatformAccount=Depends(get_current_platform_account)):
    reauthenticate(db,owner,payload)
    # A database-level lock prevents concurrent dumps from multiple application processes.
    if not db.execute(text('SELECT pg_try_advisory_xact_lock(1904380721)')).scalar_one(): raise HTTPException(409,'A backup is already running.')
    if db.query(AuditLog).filter(AuditLog.action=='platform_database_backup_created',AuditLog.created_at>datetime.now(timezone.utc)-timedelta(minutes=5)).first(): raise HTTPException(429,'Wait before creating another backup.')
    dump=shutil.which('pg_dump');restore=shutil.which('pg_restore')
    if os.name=='nt' and (not dump or not restore):
        bin_dir=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'PostgreSQL'/'18'/'bin'
        if (bin_dir/'pg_dump.exe').is_file() and (bin_dir/'pg_restore.exe').is_file():
            dump=str(bin_dir/'pg_dump.exe');restore=str(bin_dir/'pg_restore.exe')
    if not dump or not restore: raise HTTPException(503,'Server PostgreSQL backup utilities are not configured.')
    root=BASE_DIR/'backups'; dest=root/'database'
    if root.is_symlink() or dest.is_symlink(): raise HTTPException(503,'Backup storage unavailable.')
    temp=None
    try:
        dest.mkdir(parents=True,exist_ok=True,mode=0o700)
        if os.name!='nt': dest.chmod(0o700)
        name='streamvolt-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:10]+'.dump'
        final=dest/name;temp=dest/(name+'.partial')
        fd=os.open(temp,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        url=get_settings().database_url;env={k:v for k,v in os.environ.items() if not k.upper().startswith('PG')};env['PGPASSWORD']=url.password or ''
        subprocess.run([dump,'--host',url.host or 'localhost','--port',str(url.port or 5432),'--username',url.username,'--dbname',url.database,'--format','custom','--no-password','--file',str(temp)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=120)
        subprocess.run([restore,'--list',str(temp)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=30)
        if temp.stat().st_size==0: raise ValueError('empty backup')
        temp.replace(final)
        audit(db,owner,'platform_database_backup_created','database_archive',name);db.commit()
        return {'archive':name,'bytes':final.stat().st_size,'catalog_verified':True}
    except Exception:
        db.rollback();raise HTTPException(503,'Backup failed. Check server backup utilities and storage.') from None
    finally:
        if temp is not None: temp.unlink(missing_ok=True)
