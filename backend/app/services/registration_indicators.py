"""Optional first-party recognition only. No hardware fingerprint, GPS, or third-party tracking."""
import hashlib
import hmac
import re
import secrets
from backend.app.services.community_registration import encrypt_ip, reveal_registration_ip

DAYS=30  # Legacy voluntary-cookie callers only.
RECOGNITION_COOKIE_DAYS=365

def recognition_enabled(settings):
    return getattr(settings, "COMMUNITY_REGISTRATION_BROWSER_RECOGNITION_ENABLED", False) is True

def cookie_name(streamer_id):
    return 'sv_reg_browser_'+str(streamer_id)

def protected(settings, tenant, kind, value):
    key=getattr(settings,'PLATFORM_SESSION_SECRET',None)
    if not key or not value: return None
    raw=key.get_secret_value()
    if len(raw)<32: return None
    return hmac.new(raw.encode(),f'registration-v1:{tenant}:{kind}:{value}'.encode(),hashlib.sha256).hexdigest()

def collect(request, settings, tenant, consent):
    result={'ip':encrypt_ip(request,settings),'browser':None,'network':None,'device':None,'cookie':None}
    if not consent: return result
    token=request.cookies.get(cookie_name(tenant),'')
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}',token): token=secrets.token_urlsafe(32)
    result['browser']=protected(settings,tenant,'browser',token)
    if result['browser']:
        result['cookie']=token
        agent=request.headers.get('user-agent','')[:512].lower()
        result['device']='tablet' if 'ipad' in agent or 'tablet' in agent else 'mobile' if 'mobile' in agent or 'iphone' in agent or 'android' in agent else 'desktop' if any(x in agent for x in ('windows','macintosh','linux','cros')) else 'unknown'
    result['network']=protected(settings,tenant,'network',reveal_registration_ip(result['ip'],settings))
    return result


def coarse_metadata(request):
    """Parse ordinary request headers; never retain raw UA, high-entropy hints or hardware signals."""
    ua=request.headers.get('user-agent','')[:512]
    low=ua.lower()
    device='tablet' if ('ipad' in low or 'tablet' in low or ('android' in low and 'mobile' not in low)) else 'mobile' if any(x in low for x in ('mobile','iphone','android')) else 'desktop' if any(x in low for x in ('windows','macintosh','linux','cros')) else None
    os_name=None; os_version=None
    for marker,name,pattern in [('android','Android',r'Android ([0-9]+(?:\.[0-9]+)?)'),('iphone','iOS',r'OS ([0-9]+(?:_[0-9]+)?)'),('ipad','iPadOS',r'OS ([0-9]+(?:_[0-9]+)?)'),('windows','Windows',r'Windows NT ([0-9]+(?:\.[0-9]+)?)'),('cros','ChromeOS',None),('macintosh','macOS',r'Mac OS X ([0-9]+(?:_[0-9]+)?)'),('linux','Linux',None)]:
        if marker in low:
            os_name=name; m=re.search(pattern,ua,re.I) if pattern else None
            os_version=m.group(1).replace('_','.') if m else None
            if name=='Windows' and os_version=='10.0': os_version='10 or 11 (reported NT 10.0)'
            break
    browser=None; version=None
    for name,pattern in [('Edge',r'(?:EdgA|EdgiOS|Edg|Edge)/([0-9]+)'),('Opera',r'(?:OPR|OPiOS)/([0-9]+)'),('Samsung Internet',r'SamsungBrowser/([0-9]+)'),('Firefox',r'(?:Firefox|FxiOS)/([0-9]+)'),('Chrome',r'(?:Chrome|CriOS)/([0-9]+)'),('Safari',r'Version/([0-9]+).*Safari/')]:
        match=re.search(pattern,ua,re.I)
        if match: browser=name;version=match.group(1)[:8];break
    return device,{'operating_system':os_name,'os_version_reported':os_version,'browser':browser,'browser_major_version':version,'browser_type':'In-app (reported)' if any(x in low for x in ('; wv','fban/','fbav/','instagram','discord/')) else ('Standard or unreported' if browser else None)}


def discord_metadata(discord_id, membership):
    from datetime import datetime, timezone
    result={}
    try:
        if not re.fullmatch(r'[0-9]{17,20}',str(discord_id)): return result
        result['discord_account_created_at']=datetime.fromtimestamp(((int(discord_id)>>22)+1420070400000)/1000,timezone.utc).isoformat()
    except (ValueError,OverflowError,OSError): pass
    if isinstance(membership,dict):
        user=membership.get('user')
        if isinstance(user,dict) and str(user.get('id'))==str(discord_id):
            username=user.get('username')
            if isinstance(username,str): result['discord_username']=username[:100]
            joined=membership.get('joined_at')
            if isinstance(joined,str):
                try: result['discord_server_joined_at']=datetime.fromisoformat(joined.replace('Z','+00:00')).isoformat()
                except ValueError: pass
    return result


def security_metadata(request, settings, tenant, consent):
    result=collect(request,settings,tenant,consent)
    device,details=coarse_metadata(request)
    result['device']=device
    result['metadata']=details
    # Network comparison is separately configured security processing, not a browser fingerprint.
    result['network']=protected(settings,tenant,'network',reveal_registration_ip(result['ip'],settings))
    return result
