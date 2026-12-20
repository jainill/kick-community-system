"""Tenant-safe streamer onboarding for Kick and Discord.

Discord guild linking requires OAuth identity, manage-guild permission and a
platform-bot membership check. Streamers do not handle developer credentials.
"""
import secrets
from urllib.parse import urlencode
import aiohttp
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.api.auth_dependencies import get_current_dashboard_user, require_owner
from backend.app.database.dependencies import get_db
from backend.app.core.config import get_settings
from backend.app.models.dashboard_account import DashboardAccount
from backend.app.models.streamer import Streamer
from backend.app.models.discord_notification import DiscordNotification
from backend.app.models.kick_connection import KickConnection
from backend.app.services.discord_oauth_state_service import create_discord_oauth_state, consume_discord_oauth_state
from backend.app.services.discord_oauth_service import exchange_discord_code
from backend.app.services.audit_service import record_audit_log

router = APIRouter(prefix="/dashboard/onboarding", tags=["Streamer Onboarding"])
DISCORD = "https://discord.com/api/v10"

class GuildInput(BaseModel):
    guild_id: str


def _discord_configured(settings):
    return bool(settings.DISCORD_CLIENT_ID and settings.DISCORD_CLIENT_SECRET and settings.DISCORD_REDIRECT_URI and settings.get_discord_bot_token())

def _invite(settings):
    if not settings.DISCORD_CLIENT_ID: return None
    return "https://discord.com/oauth2/authorize?" + urlencode({
        "client_id": settings.DISCORD_CLIENT_ID, "scope": "bot applications.commands", "permissions": "2147483648"
    })

@router.get("/status")
def status(account: DashboardAccount=Depends(get_current_dashboard_user), db: Session=Depends(get_db)):
    settings=get_settings()
    streamer=db.query(Streamer).filter(Streamer.id==account.streamer_id).first()
    kick=db.query(KickConnection).filter(KickConnection.streamer_id==account.streamer_id, KickConnection.is_connected.is_(True)).first()
    notifications=db.query(DiscordNotification).filter(DiscordNotification.streamer_id==account.streamer_id, DiscordNotification.event_type=="giveaway_winner", DiscordNotification.enabled.is_(True)).first()
    channel_ok=bool(streamer.discord_guild_id and notifications and notifications.guild_id==streamer.discord_guild_id)
    return {"can_manage":account.role=="owner", "kick_connected":bool(kick), "kick_username":kick.kick_username if kick else None,
            "discord_guild_id":streamer.discord_guild_id, "discord_ready":bool(streamer.discord_guild_id and channel_ok),
            "discord_notification_channel_id":notifications.channel_id if channel_ok else None,
            "discord_oauth_configured":_discord_configured(settings), "bot_invite_url":_invite(settings)}

@router.post("/discord/authorize")
def authorize_guild(data:GuildInput, account:DashboardAccount=Depends(require_owner), db:Session=Depends(get_db)):
    settings=get_settings()
    if not _discord_configured(settings):
        raise HTTPException(503,"Platform owner must configure the Discord OAuth application and bot before server linking.")
    if not data.guild_id.isascii() or not data.guild_id.isdecimal() or not 15<=len(data.guild_id)<=25:
        raise HTTPException(400,"Enter a valid Discord server ID.")
    if not settings.DISCORD_REDIRECT_URI.endswith("/dashboard/onboarding/discord/callback"):
        raise HTTPException(503,"Discord OAuth redirect URL must end with /dashboard/onboarding/discord/callback.")
    conflict=db.query(Streamer).filter(Streamer.id!=account.streamer_id,Streamer.discord_guild_id==data.guild_id).first()
    if conflict: raise HTTPException(409,"This Discord server is already linked to another streamer.")
    random_state=create_discord_oauth_state(db, account.streamer_id)
    state=random_state+"."+data.guild_id
    # Hash and store the full state (including chosen guild) without additional schema fields.
    from backend.app.models.discord_oauth_state import DiscordOAuthState
    from backend.app.services.discord_oauth_state_service import hash_oauth_state
    record=db.query(DiscordOAuthState).filter(DiscordOAuthState.state_hash==hash_oauth_state(random_state)).first()
    record.state_hash=hash_oauth_state(state)
    db.commit()
    url="https://discord.com/oauth2/authorize?" + urlencode({"client_id":settings.DISCORD_CLIENT_ID,"response_type":"code", "redirect_uri":settings.DISCORD_REDIRECT_URI,"scope":"identify guilds", "state":state,"prompt":"consent"})
    return {"authorization_url":url}

@router.get("/discord/callback")
async def discord_callback(code:str|None=None,state:str|None=None,error:str|None=None,
                           account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    if error or not code or not state or len(state)>300: raise HTTPException(400,"Discord authorization cancelled or missing valid parameters.")
    parts=state.rsplit(".",1)
    if len(parts)!=2 or not parts[1].isdigit(): raise HTTPException(400,"Invalid Discord OAuth state.")
    guild_id=parts[1]
    authorized_streamer=consume_discord_oauth_state(db,state)
    if authorized_streamer!=account.streamer_id: raise HTTPException(403,"Discord authorization expired or belongs to a different account.")
    settings=get_settings()
    try:
        tokens=await exchange_discord_code(code)
        access_token=tokens.get("access_token")
        if not access_token: raise RuntimeError("Discord returned no access token.")
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
            async with http.get(DISCORD+"/users/@me/guilds",headers={"Authorization":f"Bearer {access_token}"}) as response:
                if response.status!=200: raise RuntimeError(f"Could not verify server permissions (HTTP {response.status}).")
                guilds=await response.json()
            candidate=next((g for g in guilds if str(g.get("id"))==guild_id),None)
            if not candidate or not (candidate.get("owner") or (int(candidate.get("permissions","0")) & (0x8|0x20))):
                raise HTTPException(403,"Your Discord account must own or manage this server.")
            async with http.get(DISCORD+"/guilds/"+guild_id, headers={"Authorization":f"Bot {settings.get_discord_bot_token()}"}) as response:
                if response.status!=200: raise HTTPException(409,"Invite the StreamVolt Discord bot to the selected server first, then reconnect.")
        conflict=db.query(Streamer).filter(Streamer.id!=account.streamer_id,Streamer.discord_guild_id==guild_id).first()
        if conflict: raise HTTPException(409,"This Discord server is linked to another StreamVolt streamer.")
        streamer=db.query(Streamer).filter(Streamer.id==account.streamer_id).with_for_update().first()
        old=streamer.discord_guild_id
        streamer.discord_guild_id=guild_id
        if old!=guild_id:
            for item in db.query(DiscordNotification).filter(DiscordNotification.streamer_id==account.streamer_id).all():
                item.enabled=False
        record_audit_log(db,streamer_id=account.streamer_id,action="discord_server_connected",actor_role=account.role,
                         target_type="streamer",target_id=streamer.id,before_data={"discord_guild_id":old},
                         after_data={"discord_guild_id":guild_id},source="dashboard")
        db.commit()
        return RedirectResponse(f"{get_settings().dashboard_url()}/streamer/settings/discord?discord_connected=1",status_code=303)
    except (aiohttp.ClientError,TimeoutError,RuntimeError,ValueError) as exc:
        raise HTTPException(502,str(exc)) from exc

@router.post("/discord/disconnect")
def disconnect_discord(account:DashboardAccount=Depends(require_owner),db:Session=Depends(get_db)):
    streamer=db.query(Streamer).filter(Streamer.id==account.streamer_id).with_for_update().first()
    old=streamer.discord_guild_id
    streamer.discord_guild_id=None
    for item in db.query(DiscordNotification).filter(DiscordNotification.streamer_id==account.streamer_id).all(): item.enabled=False
    record_audit_log(db,streamer_id=account.streamer_id,action="discord_server_disconnected",actor_role=account.role,
                     target_type="streamer",target_id=streamer.id,before_data={"discord_guild_id":old},source="dashboard")
    db.commit()
    return {"success":True}
