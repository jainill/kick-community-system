"""Public registration through a private one-use Discord-issued link or legacy OAuth."""
import secrets
import hashlib
from html import escape
from urllib.parse import urlencode, parse_qs
import aiohttp
from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from pydantic import ValidationError
from backend.app.core.config import get_settings
from backend.app.database.dependencies import get_db
from backend.app.services.community_registration import (PREFIX, COOKIE, RegistrationError, public_origin, public_prefix, session, rotate, verify_identity, existing, finish, oauth_state, record_identity_mismatch)
from backend.app.services.discord_oauth_service import get_discord_user
from backend.app.services.registration_vpn import vpn_mode, check_connection
from backend.app.models.community_registration import CommunityRegistrationEvent, CommunityRegistrationSession
from backend.app.services.community_registration import now
from datetime import timedelta

router=APIRouter(prefix=PREFIX, include_in_schema=False)
HEADERS={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"}

def page(message,form='',status=200):
    # no-referrer can turn a browser form POST's Origin into null.
    # The verified form has a clean URL; allow same-origin referrers only.
    headers = {**HEADERS, 'Referrer-Policy': 'same-origin'} if form else HEADERS
    return HTMLResponse(f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Community registration</title><style>body{{font:16px system-ui;background:#101010;color:#f5f5f5;margin:0;padding:24px}}main{{max-width:440px;margin:5vh auto;background:#1e1e1e;border:1px solid #303030;border-radius:14px;padding:24px}}input,button{{display:block;width:100%;box-sizing:border-box;padding:12px;margin:8px 0 18px;background:#141414;color:#f5f5f5;border:1px solid #505050;border-radius:7px;font:inherit}}button{{background:#accf69;color:#101010;border:0}}small{{display:block;line-height:1.5;color:#c4c4c4}}a{{color:#c5ee78}}</style></head><body><main><h1>Community registration</h1><p>{escape(message)}</p>{form}</main></body></html>''',status_code=status,headers=headers)

def form_proof(token, recognition=False):
    # The rotated 256-bit session token is available only in the HttpOnly cookie.
    # A domain-separated digest is exposed only in the same-origin form.
    return hashlib.sha256(('sv-registration-form-v2:'+('recognition-disclosed:' if recognition else '')+token).encode()).hexdigest()


def allowed_form_origin(request, origin):
    supplied=request.headers.get('origin')
    if supplied not in (None, '', 'null', origin): return False
    if request.headers.get('sec-fetch-site') == 'cross-site': return False
    referrer=request.headers.get('referer')
    if referrer and not (referrer == origin or referrer.startswith(origin+'/')): return False
    return True


def enabled():
    s=get_settings()
    if not s.COMMUNITY_WEB_REGISTRATION_ENABLED: raise HTTPException(404,'Web registration is disabled.')
    try: origin=public_origin(s)
    except RegistrationError: raise HTTPException(503,'Registration is temporarily unavailable.')
    return s,origin

def cookie(response,token,s):
    response.set_cookie(COOKIE,token,max_age=1800,secure=True,httponly=True,samesite='lax',path=public_prefix(s))
    return response

def redirect(s,url,token=None):
    response=RedirectResponse(url,status_code=303,headers=HEADERS)
    return cookie(response,token,s) if token else response

def fail(db,exc):
    db.rollback(); return page(str(exc),status=400)

@router.get('/privacy')
def registration_privacy():
    s=get_settings()
    from backend.app.services.registration_indicators import recognition_enabled, RECOGNITION_COOKIE_DAYS
    notice='Discord identity, community membership and submitted usernames are processed to register members. Security records and investigation notes are restricted to the platform owner and retained until community membership is removed, subject to applicable deletion obligations. Ordinary request headers provide coarse device, reported OS and browser information; Discord account and server joining dates and recent registration attempt counts may be recorded. Expired registration sessions are removed; anonymous registration security events and dashboard login security records are subject to a 30-day rolling retention policy. Member-linked security records are retained until member removal; protected backups may retain earlier records until rotated. Network and browser indicators support manual reviews and do not automatically determine registration approval. No GPS or hardware fingerprinting is used. '
    if recognition_enabled(s): notice+=f'A first-party browser recognition cookie is used for abuse prevention and to recognize repeat registrations in the same community, for up to {RECOGNITION_COOKIE_DAYS} days on the browser (subject to browser limits). Protected member-linked recognition records are retained until member removal. '
    else: notice+='New browser recognition cookies are not enabled. Previously lawfully collected member records remain subject to deletion obligations. '
    if s.COMMUNITY_REGISTRATION_IP_ENABLED: notice+='Public connection IP may be recorded in encrypted form for security. '
    mode = vpn_mode(s)
    if mode != 'disabled':
        notice+='Public connection IP is sent to Proxycheck.io for security checks; StreamVolt does not send account identifiers with that check. Network results are indicators and may be inaccurate. '
        if mode == 'block': notice+='Detected VPN, proxy or Tor connections may require retrying. Contact community staff about incorrect results. '
        else: notice+='Monitoring does not block registration based on the network result. '
    return page(notice+'For privacy requests, contact StreamVolt at kcms.work@gmail.com or your community staff.')

@router.get('/start')
def start(ticket:str, db:Session=Depends(get_db)):
    s,origin=enabled()
    try:
        row=session(db,ticket,'issued')
        if row.confirmation_hash:
            token=rotate(row,'bot_form'); db.commit(); return redirect(s,public_prefix(s)+'/form',token)
        token=rotate(row,'oauth'); db.commit()
        url='https://discord.com/oauth2/authorize?'+urlencode({'client_id':s.DISCORD_CLIENT_ID,'response_type':'code','redirect_uri':origin+public_prefix(s)+'/callback','scope':'identify','state':oauth_state(token)})
        return redirect(s,url,token)
    except RegistrationError as exc: return fail(db,exc)

async def discord_identity(s,origin,code):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
        async with http.post('https://discord.com/api/oauth2/token',data={'client_id':s.DISCORD_CLIENT_ID,'client_secret':s.DISCORD_CLIENT_SECRET.get_secret_value(),'grant_type':'authorization_code','code':code,'redirect_uri':origin+public_prefix(s)+'/callback'}) as r:
            if r.status!=200: raise RegistrationError('Discord authorization failed. Start again.')
            data=await r.json()
    return (await get_discord_user(data['access_token']))['id']

async def membership(s,guild,discord_id):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as http:
        async with http.get(f'https://discord.com/api/v10/guilds/{guild}/members/{discord_id}',headers={'Authorization':'Bot '+s.get_discord_bot_token()}) as r:
            if r.status!=200: raise RegistrationError('Community membership could not be confirmed. Start again in Discord.')
            return await r.json()

@router.get('/callback')
async def callback(request:Request,code:str='',state:str='',db:Session=Depends(get_db)):
    s,origin=enabled(); token=request.cookies.get(COOKIE,'')
    if not code or not state or not token or not secrets.compare_digest(oauth_state(token),state): return page('Authorization session does not match. Start again in Discord.',status=400)
    try:
        # Read/consume OAuth state before network I/O, so callbacks cannot be replayed.
        row=session(db,token,'oauth'); row.stage='exchanging'; rid=row.id; expected=row.discord_id; guild=row.guild_id; db.commit()
        actual=await discord_identity(s,origin,code)
        if actual!=expected:
            record_identity_mismatch(db,token)
            raise RegistrationError('Discord account mismatch. Start again using the correct account.')
        await membership(s,guild,actual)
        row=session(db,token,'exchanging'); verify_identity(row,actual)
        if row.id!=rid: raise RegistrationError('Authorization session does not match.')
        if existing(db,row.streamer_id,row.discord_id): row.stage='consumed';db.commit();return page('Your Discord account is already registered in this community.')
        fresh=rotate(row,'verified');db.commit();return redirect(s,public_prefix(s)+'/form',fresh)
    except RegistrationError as exc: return fail(db,exc)
    except Exception:
        db.rollback();return page('Discord authorization could not be completed. Start again in Discord.',status=503)

@router.get('/form')
def form(request:Request,db:Session=Depends(get_db)):
    s,_=enabled()
    try:
        token=request.cookies.get(COOKIE,'')
        bot_mode=getattr(s,'COMMUNITY_REGISTRATION_BOT_CONFIRMATION',False)
        session(db,token,'bot_form' if bot_mode else 'verified')
        from backend.app.services.registration_indicators import recognition_enabled
        proof='<input type="hidden" name="form_proof" value="'+form_proof(token,recognition_enabled(s))+'">'
        recognition_notice=' A first-party browser recognition cookie is used for abuse prevention.' if recognition_enabled(s) else ''
        if s.COMMUNITY_REGISTRATION_IP_ENABLED: recognition_notice+=' Public connection IP may be recorded in encrypted form.'
        if vpn_mode(s) != 'disabled': recognition_notice+=' Public connection IP is checked by Proxycheck.io.'
        return page('Enter your Kick and Rainbet usernames to register.',f'<form method="post" action="{public_prefix(s)}/complete">{proof}<label>Kick username<input name="kick" maxlength="100" required></label><label>Rainbet username<input name="rainbet" maxlength="100" required></label><small>Registration and technical security information are processed for abuse prevention.{recognition_notice} <a href="{public_prefix(s)}/privacy" target="_blank" rel="noopener noreferrer">Privacy notice</a>.</small><button type="submit">Register</button></form>')
    except RegistrationError as exc:return fail(db,exc)

@router.post('/complete')
async def complete(request:Request,db:Session=Depends(get_db)):
    s,origin=enabled()
    if not allowed_form_origin(request,origin): return page('Invalid registration origin.',status=403)
    if request.headers.get('content-type','').split(';')[0]!='application/x-www-form-urlencoded': return page('Invalid form.',status=400)
    body=bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body)>4096:return page('Form is too large.',status=413)
    try:
        from backend.app.services.registration_indicators import recognition_enabled
        bot_mode=getattr(s,'COMMUNITY_REGISTRATION_BOT_CONFIRMATION',False)
        values=parse_qs(body.decode(),max_num_fields=3,strict_parsing=True)
        proof=values.pop('form_proof',[])
        token=request.cookies.get(COOKIE,'')
        if not token or len(token)>128 or len(proof)!=1 or not secrets.compare_digest(proof[0],form_proof(token,recognition_enabled(s))):
            return page('Registration form could not be verified. Return to the form or start again in Discord.',status=403)
        if set(values)!={'kick','rainbet'} or any(len(v)!=1 for v in values.values()):raise ValueError()
        from backend.app.schemas.user import UserRegistration
        token=request.cookies.get(COOKIE,'');stage='bot_form' if bot_mode else 'verified';row=session(db,token,stage);guild=row.guild_id;discord_id=row.discord_id
        UserRegistration(discord_id=discord_id,kick_username=values['kick'][0],rainbet_username=values['rainbet'][0])
        db.rollback()
        member_data=await membership(s,guild,discord_id)
        row=session(db,token,stage)
        network_result='disabled'
        if vpn_mode(s) != 'disabled':
            # Consume this check opportunity before network I/O; one lookup per ticket.
            row.stage='checking'; db.commit()
            network_result=await check_connection(request,s)
            row=session(db,token,'checking')
            if vpn_mode(s)=='block' and network_result=='detected':
                row.stage='consumed'
                db.add(CommunityRegistrationEvent(streamer_id=row.streamer_id,event_type='vpn_retry_required',created_at=now()))
                db.commit()
                return page('A VPN or proxy may be in use. Start again in Discord without that connection, or contact community staff if this is incorrect.',status=403)
        # The private link is issued by the Discord interaction, redeemed once,
        # and rotated into an HttpOnly session. It is a bearer credential, not
        # an independent proof of the browser user's Discord identity.
        from backend.app.services.registration_indicators import security_metadata,discord_metadata,cookie_name,recognition_enabled,RECOGNITION_COOKIE_DAYS
        indicators=security_metadata(request,s,row.streamer_id,recognition_enabled(s))
        # An orphaned browser cookie must not resurrect a removed member's recognition reference.
        # Only reuse a cookie when its protected reference belongs to an existing active member.
        if indicators['cookie'] and request.cookies.get(cookie_name(row.streamer_id)) == indicators['cookie']:
            from backend.app.models.user import User
            from backend.app.services.registration_indicators import protected
            E=CommunityRegistrationEvent
            active=db.query(E.id).join(User,User.id==E.user_id).filter(E.streamer_id==row.streamer_id,User.streamer_id==row.streamer_id,User.status!='deleted',E.event_type.in_(['registration_completed','duplicate_details']),E.browser_match==indicators['browser']).first()
            if not active:
                indicators['cookie']=secrets.token_urlsafe(32)
                indicators['browser']=protected(s,row.streamer_id,'browser',indicators['cookie'])
        details=indicators['metadata']
        details.update(discord_metadata(row.discord_id,member_data))
        details['registration_links_last_30_minutes']=db.query(CommunityRegistrationSession).filter_by(streamer_id=row.streamer_id,discord_id=row.discord_id).filter(CommunityRegistrationSession.created_at>=now()-timedelta(minutes=30)).count()
        details['network_check']=network_result
        name=cookie_name(row.streamer_id)
        status=finish(db,row,values['kick'][0],values['rainbet'][0],None,s,network_result=network_result,browser_match=indicators['browser'],device_category=indicators['device'],network_match=indicators['network'],captured_ip=indicators['ip'],metadata=details)
        response=page({'already':'Your Discord account is already registered in this community.','approved':'Registration completed successfully!','review':'Registration submitted for admin review.'}[status])
        response.delete_cookie(COOKIE,path=public_prefix(s),secure=True,httponly=True,samesite='lax')
        if status in ('approved','review') and indicators['cookie']:
            response.set_cookie(name,indicators['cookie'],max_age=RECOGNITION_COOKIE_DAYS*86400,path=public_prefix(s),secure=True,httponly=True,samesite='lax')
        elif not recognition_enabled(s) and request.cookies.get(name):
            response.delete_cookie(name,path=public_prefix(s),secure=True,httponly=True,samesite='lax')
        return response
    except RegistrationError as exc:return fail(db,exc)
    except (ValueError,ValidationError):db.rollback();return page('Enter valid Kick and Rainbet usernames. Return to the form to retry.',status=400)
    except IntegrityError:db.rollback();return page('Registration could not be completed twice. Start again in Discord.',status=409)
    except Exception:db.rollback();return page('Registration temporarily unavailable. Try again.',status=503)
