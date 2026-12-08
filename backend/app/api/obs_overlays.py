"""Read-only OBS feeds and owner-managed, isolated display presets.
Tokens are hashed at rest and supplied in a header, not a logged URL.
No changes to existing feature calculations, selection or queue mutations.
"""
from datetime import datetime, timezone
from hashlib import sha256
from decimal import Decimal
import re
import secrets
from typing import Literal
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Header, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from backend.app.api.auth_dependencies import require_owner
from backend.app.database.dependencies import get_db
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.system_setting import SystemSetting
from backend.app.models.streamer import Streamer
from backend.app.models.user import User
from backend.app.models.slot_queue import SlotRequest, StreamerChatSettings
from backend.app.models.bonus_hunt import BonusHunt
from backend.app.models.tournament import Tournament
from backend.app.models.giveaway_entry import GiveawayEntry
from backend.app.models.giveaway_draw import GiveawayDraw
from backend.app.models.hunt_prediction import HuntPrediction, HuntPredictionGuess
from backend.app.services.giveaway_service import active_queue, giveaway_control
from backend.app.services.giveaway_claim_service import claim_view
from backend.app.api.bonus_hunts import details as hunt_details
from backend.app.api.tournaments import render as tournament_details
from backend.app.services.community_points_service import get_leaderboard
from backend.app.services.service_policy import dashboard_policy, expiration_enforced
from backend.app.services.live_feature_policy import live_enabled
from backend.app.services.audit_service import record_audit_log

router = APIRouter(prefix='/obs-overlays', tags=['OBS overlays'])
Kind = Literal['queue','hunt','tournament','giveaway','prediction','leaderboard']
CATEGORY = 'obs_overlay_v1'
SECTIONS = {'queue':'slot-queue','hunt':'bonus-hunts','tournament':'tournaments','giveaway':'giveaways','prediction':'predictions','leaderboard':'points-shop'}
TITLES = {'queue':'SLOT REQUESTS','hunt':'BONUS HUNT','tournament':'SLOT TOURNAMENT','giveaway':'LIVE GIVEAWAY','prediction':'PREDICTIONS','leaderboard':'COMMUNITY LEADERBOARD'}
HEX = r'^#[0-9a-fA-F]{6}$'
class Style(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(default='',max_length=80)
    background: str = Field(default='#161616',pattern=HEX)
    accent: str = Field(default='#C5EE78',pattern=HEX)
    text: str = Field(default='#F5F5F5',pattern=HEX)
    muted: str = Field(default='#B4B4B4',pattern=HEX)
    border: str = Field(default='#303030',pattern=HEX)
    opacity: int = Field(default=95,ge=0,le=100)
    radius: int = Field(default=8,ge=0,le=30)
    width: int = Field(default=480,ge=300,le=1600)
    height: int = Field(default=320,ge=100,le=1400)
    font: Literal['system','Arial','Verdana','Tahoma','monospace'] = 'system'
    font_size: int = Field(default=16,ge=11,le=32)
    weight: Literal['400','500','600','700','800'] = '700'
    padding: int = Field(default=8,ge=2,le=30)
    gap: int = Field(default=4,ge=0,le=20)
    scroll_speed: int = Field(default=28,ge=5,le=120)
    scroll_pause: int = Field(default=1,ge=0,le=10)
    auto_scroll: bool = True
    show_title: bool = True
    show_count: bool = True
    show_numbers: bool = True
    show_names: bool = True
    show_instructions: bool = True
    show_stats: bool = True
    show_highlights: bool = True
    show_list: bool = True
    show_amounts: bool = True
    hide_empty: bool = False
    animate: bool = True
    alignment: Literal['left','center','right'] = 'left'
class Preset(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1,max_length=60,pattern=r'\S')
    kind: Kind
    source_id: int | None = Field(default=None,ge=1)
    style: Style = Field(default_factory=Style)
    enabled: bool = True

def headers(response):
    response.headers['Cache-Control']='no-store, private'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Content-Type-Options']='nosniff'

def policy(db, tenant, kind):
    streamer=db.query(Streamer).filter_by(id=tenant,is_active=True).first()
    if not streamer or expiration_enforced(db,tenant): raise HTTPException(404,'Overlay unavailable')
    p=dashboard_policy(db,tenant); section=SECTIONS[kind]
    if p.maintenance or section in p.disabled_sections or not live_enabled(db,tenant,section):
        raise HTTPException(403,'Overlay unavailable')

def row_for(db, tenant, key, lock=False):
    if not re.fullmatch(r'[0-9a-f]{32}',key): raise HTTPException(404,'Overlay unavailable')
    q=db.query(SystemSetting).filter_by(streamer_id=tenant,category=CATEGORY,key=key)
    row=(q.with_for_update() if lock else q).first()
    if not row: raise HTTPException(404,'Overlay unavailable')
    return row

def public_preset(row):
    v=row.value or {}
    return {'id':row.key,**Preset.model_validate(v['preset']).model_dump(),'has_url':bool(v.get('token_hash'))}

def safe_entry(e):
    if not e:return None
    return {k:e.get(k) for k in ('slot','bet','payout','multiplier')}

def source_query(db, tenant, kind):
    model=BonusHunt if kind=='hunt' else Tournament
    return db.query(model).filter_by(streamer_id=tenant,is_public=True)

def sources(db,tenant,kind):
    if kind not in ('hunt','tournament'):return []
    return [{'id':h.id,'title':h.title,'status':h.status} for h in source_query(db,tenant,kind).order_by((BonusHunt if kind=='hunt' else Tournament).id.desc()).limit(100).all()]

def choose_source(db,tenant,preset):
    kind=preset.kind; model=BonusHunt if kind=='hunt' else Tournament
    q=source_query(db,tenant,kind)
    if preset.source_id is not None: return q.filter_by(id=preset.source_id).first()
    return q.filter(model.status.in_(('active','paused') if kind=='hunt' else ('active',))).order_by(model.id.desc()).first()

def feed(db,tenant,preset):
    kind=preset.kind; policy(db,tenant,kind)
    if kind=='queue':
        settings=db.query(StreamerChatSettings).filter_by(streamer_id=tenant).first()
        rows=db.query(SlotRequest.slot_name,SlotRequest.kick_username).filter_by(streamer_id=tenant,status='pending').order_by(SlotRequest.created_at.asc(),SlotRequest.id.asc()).all()
        return {'open':settings.slot_command_enabled if settings else True,'command':settings.slot_command if settings else '!sc','count':len(rows),'rows':[{'slot':r[0],'name':r[1] if preset.style.show_names else ''} for r in rows]}
    if kind=='hunt':
        h=choose_source(db,tenant,preset)
        if not h:return None
        d=hunt_details(h,public=True)
        return {**{k:d[k] for k in ('title','status','currency','starting_balance','total_payout','opened_bonuses','total_bonuses','average_multiplier','break_even_multiplier')},'best_win':safe_entry(d['best_win']),'best_multiplier':safe_entry(d['best_multiplier']),'entries':[safe_entry(e) for e in d['entries']]}
    if kind=='tournament':
        t=choose_source(db,tenant,preset)
        if not t:return None
        d=tournament_details(db,t,public=True)
        # Use only the already-computed match values, not new winner rules.
        people={p['id']:p for p in d['participants']}
        def side(m,key):
            p=people.get(m.get(key))
            if not p:return None
            return {'slot':p['slot'],'name':p['kick_username'] if preset.style.show_names else '', 'bet':p['bet'],'payout':m.get('payout_'+key),'multiplier':m.get('multiplier_'+key),'won':m.get('winner')==p['id']}
        rounds=[]
        for r in d['rounds']:
            rounds.append({'number':r['number'],'matches':[{'a':side(m,'a'),'b':side(m,'b'),'complete':m.get('winner') is not None} for m in r['matches']]})
        recorded=[side for r in rounds for m in r['matches'] for side in (m['a'],m['b']) if side and side['payout'] is not None]
        # Display-only summaries from recorded buy and payout fields; no changes to tournament rules.
        total_cost=sum((Decimal(str(x['bet'])) for x in recorded),Decimal(0))
        total_won=sum((Decimal(str(x['payout'])) for x in recorded),Decimal(0))
        xs=[Decimal(str(x['multiplier'])) for x in recorded if x['multiplier'] is not None]
        summary={'buys':len(recorded),'cost':float(total_cost),'won':float(total_won),'average':float(sum(xs,Decimal(0))/len(xs)) if xs else None}
        # Display participants before the first round; avoid pretending a match is active.
        return {'title':d['title'],'status':d['status'],'currency':d['currency'],'format':d['format'],'summary':summary,'rounds':rounds,'participants':[{'slot':p['slot'],'name':p['kick_username'] if preset.style.show_names else '', 'bet':p['bet']} for p in d['participants']]}
    if kind=='giveaway':
        g=active_queue(db,tenant)
        if not g:return None
        control=giveaway_control(db,tenant,g.id)
        entries=db.query(GiveawayEntry.kick_username).filter_by(streamer_id=tenant,giveaway_id=g.id).filter(GiveawayEntry.user_id.isnot(None),~GiveawayEntry.user_id.in_(control['excluded_ids'])).order_by(GiveawayEntry.id.asc()).all()
        d=db.query(GiveawayDraw).filter_by(streamer_id=tenant).order_by(GiveawayDraw.id.desc()).first()
        result={'keyword':g.keyword,'open':not control['paused'],'count':len(entries),'draw':None,'server_time':datetime.now(timezone.utc).isoformat()}
        if d and len(d.winners or [])==1:
            w=d.winners[0]
            # Claim key is imported below rather than assuming a storage format.
            from backend.app.services.giveaway_claim_service import get_claim
            claim=get_claim(db,tenant,d.id,w['user_id'])
            if claim:
                v=claim_view(claim)
                if v.get('status') in ('awaiting','confirmed','expired','paid_recorded'):
                    drawn=d.drawn_at
                    if drawn.tzinfo is None:drawn=drawn.replace(tzinfo=timezone.utc)
                    age=(datetime.now(timezone.utc)-drawn).total_seconds()
                    if age<45 and v.get('status')!='dismissed':
                        result['draw']={'id':d.id,'name':w['kick_username'],'status':v['status'],'deadline':v.get('deadline'),'drawn_at':drawn.isoformat(),'names':[x.get('kick_username','') for x in (d.entry_snapshot or []) if x.get('kick_username')]}
        return result
    if kind=='prediction':
        e=db.query(HuntPrediction).join(BonusHunt,BonusHunt.id==HuntPrediction.hunt_id).filter(HuntPrediction.streamer_id==tenant,BonusHunt.streamer_id==tenant,BonusHunt.is_public.is_(True),HuntPrediction.status.in_(['open','closed','settled'])).order_by(HuntPrediction.id.desc()).first()
        if not e:return None
        rows=db.query(HuntPredictionGuess).filter_by(streamer_id=tenant,prediction_id=e.id).order_by(HuntPredictionGuess.id.asc()).all()
        result={'status':e.status,'participants':len({r.discord_user_id for r in rows}),'balance_guesses':sum(r.category=='balance' for r in rows),'highest_x_guesses':sum(r.category=='highest_x' for r in rows),'final_balance':str(e.final_balance) if e.status=='settled' and e.final_balance is not None else None,'final_highest_x':str(e.final_highest_x) if e.status=='settled' and e.final_highest_x is not None else None}
        result['rows']=[]
        if preset.style.show_list:
            # Resolve current public names in this tenant only. Never serialize identity keys.
            # A deleted or re-registered identity must not reveal a historical private identity.
            identities=db.query(HuntPredictionGuess.discord_user_id).filter_by(streamer_id=tenant,prediction_id=e.id)
            people={u.discord_id:u for u in db.query(User).filter(User.streamer_id==tenant,User.status=='approved',User.discord_id.in_(identities)).all()} if preset.style.show_names else {}
            def aware(t): return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
            grouped={}
            for r in rows:
                member=people.get(r.discord_user_id)
                name=member.kick_username if member and (not member.created_at or aware(member.created_at)<=aware(r.updated_at)) else None
                item=grouped.setdefault(r.discord_user_id,{'name':(name or 'Registered member') if preset.style.show_names else '', 'balance':None,'highest_x':None})
                if r.category in ('balance','highest_x') and preset.style.show_amounts:
                    item[r.category]=format(r.value,'.2f')
            result['rows']=list(grouped.values())
        return result
    return {'rows':[{'name':(u.kick_username or 'Viewer') if preset.style.show_names else '', 'points':int(balance)} for u,balance in get_leaderboard(db,tenant,50)]}

def validate_source(db,tenant,p):
    policy(db,tenant,p.kind)
    if p.source_id is not None:
        if p.kind not in ('hunt','tournament') or not source_query(db,tenant,p.kind).filter_by(id=p.source_id).first():raise HTTPException(422,'Choose a public session from this workspace')

def lock_tenant(db,tenant):
    if not db.query(Streamer).filter_by(id=tenant,is_active=True).with_for_update().first():raise HTTPException(404,'Workspace unavailable')

def audit(db,tenant,action,key):
    record_audit_log(db,streamer_id=tenant,actor_role='owner',action=action,target_type='obs_overlay',target_id=key,source='dashboard')

@router.get('/presets')
def list_presets(response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response)
    rows=db.query(SystemSetting).filter_by(streamer_id=account.streamer_id,category=CATEGORY).order_by(SystemSetting.id).all()
    return {'tenant':account.streamer_id,'presets':[public_preset(r) for r in rows]}

@router.get('/sources/{kind}')
def list_sources(kind:Kind,response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response);policy(db,account.streamer_id,kind);return sources(db,account.streamer_id,kind)

@router.post('/preview')
def preview(preset:Preset,response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response);validate_source(db,account.streamer_id,preset);return feed(db,account.streamer_id,preset)

@router.post('/presets')
def create(preset:Preset,response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response);tenant=account.streamer_id;lock_tenant(db,tenant);validate_source(db,tenant,preset)
    if db.query(SystemSetting).filter_by(streamer_id=tenant,category=CATEGORY).count()>=60:raise HTTPException(409,'Maximum 60 presets per workspace')
    key=uuid4().hex;row=SystemSetting(streamer_id=tenant,category=CATEGORY,key=key,value={'preset':preset.model_dump(),'token_hash':None});db.add(row);audit(db,tenant,'obs_preset_created',key);db.commit();return public_preset(row)

@router.put('/presets/{key}')
def save(key:str,preset:Preset,response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response);tenant=account.streamer_id;lock_tenant(db,tenant);row=row_for(db,tenant,key,True);validate_source(db,tenant,preset)
    old=dict(row.value or {}); previous=Preset.model_validate(old['preset'])
    if previous.kind!=preset.kind:raise HTTPException(422,'Preset type cannot change')
    if previous!=preset:
        row.value={**old,'preset':preset.model_dump()};audit(db,tenant,'obs_preset_updated',key);db.commit()
    return public_preset(row)

@router.post('/presets/{key}/rotate')
def rotate(key:str,response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response);tenant=account.streamer_id;lock_tenant(db,tenant);row=row_for(db,tenant,key,True);p=Preset.model_validate(row.value['preset']);validate_source(db,tenant,p)
    token=secrets.token_urlsafe(32);row.value={**row.value,'token_hash':sha256(token.encode()).hexdigest()};audit(db,tenant,'obs_url_rotated',key);db.commit();return {'token':token}

@router.post('/presets/{key}/revoke')
def revoke(key:str,response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response);tenant=account.streamer_id;lock_tenant(db,tenant);row=row_for(db,tenant,key,True);row.value={**row.value,'token_hash':None};audit(db,tenant,'obs_url_revoked',key);db.commit();return {'ok':True}

@router.delete('/presets/{key}')
def delete(key:str,response:Response,account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    headers(response);tenant=account.streamer_id;lock_tenant(db,tenant);row=row_for(db,tenant,key,True);db.delete(row);audit(db,tenant,'obs_preset_deleted',key);db.commit();return {'ok':True}

@router.get('/feed/{tenant}/{key}')
def read(tenant:int,key:str,response:Response,authorization:str=Header(default=''),db:Session=Depends(get_db)):
    headers(response);row=row_for(db,tenant,key);v=row.value or {};expected=v.get('token_hash')
    if not expected or not re.fullmatch(r'Bearer [A-Za-z0-9_-]{43}',authorization) or not secrets.compare_digest(expected,sha256(authorization[7:].encode()).hexdigest()):raise HTTPException(404,'Overlay unavailable')
    p=Preset.model_validate(v['preset'])
    if not p.enabled:raise HTTPException(404,'Overlay unavailable')
    return {'kind':p.kind,'style':p.style.model_dump(),'data':feed(db,tenant,p)}
