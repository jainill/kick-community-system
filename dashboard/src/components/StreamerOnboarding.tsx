import { uiConfirm } from "./UiDialog";
import { useEffect, useState } from "react";
import { api } from "../services/api";
import KickConnectionPanel from "./KickConnectionPanel";

type Status={can_manage:boolean;kick_connected:boolean;kick_username:string|null;discord_guild_id:string|null;discord_ready:boolean;discord_notification_channel_id:string|null;discord_oauth_configured:boolean;bot_invite_url:string|null};
function errorText(e:unknown){const d=(e as {response?:{data?:{detail?:string}}})?.response?.data?.detail;return d || "Connection failed. Check the API server logs.";}
export default function StreamerOnboarding({showKick=true}:{showKick?:boolean}){
 const [status,setStatus]=useState<Status|null>(null);const [guild,setGuild]=useState("");const [busy,setBusy]=useState(false);const [error,setError]=useState("");
 async function refresh(){try{const r=await api.get<Status>("/dashboard/onboarding/status");setStatus(r.data);setGuild(g=>g||r.data.discord_guild_id||"");setError("");}catch(e){setError(errorText(e));}}
 useEffect(()=>{void refresh();},[]);
 async function connect(){if(!/^\d{15,25}$/.test(guild.trim())){setError("Enter the Discord server ID first.");return;}setBusy(true);setError("");try{const r=await api.post<{authorization_url:string}>("/dashboard/onboarding/discord/authorize",{guild_id:guild.trim()});const url=new URL(r.data.authorization_url);if(url.origin!=="https://discord.com")throw Error("Unexpected Discord authorization URL");window.location.assign(url.href);}catch(e){setError(errorText(e));setBusy(false);}}
 async function disconnect(){if(!await uiConfirm("Disconnect this Discord server? Winner announcements will be disabled until another channel is selected."))return;setBusy(true);try{await api.post("/dashboard/onboarding/discord/disconnect");await refresh();}catch(e){setError(errorText(e));}finally{setBusy(false);}}
 return <div className="content-card"><div className="section-heading"><div><h3>Streamer Setup</h3><p>Connect your channel and server. StreamVolt developer credentials are managed by the platform owner.</p></div><button className="nv-neutral-button" onClick={()=>void refresh()}>Refresh status</button></div>
 <div className="detail-grid"><div><small>Kick</small><strong>{status?.kick_connected?`Connected @${status.kick_username}`:"Not connected"}</strong></div><div><small>Discord</small><strong>{status?.discord_guild_id?`Server ${status.discord_guild_id}`:"Not connected"}</strong></div><div><small>Winner notifications</small><strong>{status?.discord_ready?"Channel configured":"Needs channel selection"}</strong></div></div>
 {status&&<div className="nv-setup-section"><h4>Setup checklist</h4><p>{status.kick_connected?"✓":"○"} Connect Kick channel · {status.discord_guild_id?"✓":"○"} Link Discord server · {status.discord_ready?"✓":"○"} Select winner notification channel</p><small>These indicators reflect saved configuration, not live delivery. Test a notification before going live.</small></div>}
 {showKick&&<KickConnectionPanel />}
 <div className="nv-setup-section"><h3>Discord Server</h3><p>Invite the StreamVolt bot, then authorize the server you own or manage. After connecting, choose the announcement channel below.</p>
 {status?.bot_invite_url&&<a href={status.bot_invite_url} target="_blank" rel="noopener noreferrer">Invite StreamVolt Discord Bot</a>}
 {!status?.discord_oauth_configured&&<p>Discord self-service OAuth is not configured yet. The platform owner must configure its Discord application callback first.</p>}
 {status?.can_manage&&<div className="table-actions" style={{marginTop:12,alignItems:"center"}}><input aria-label="Discord server ID" placeholder="Discord server ID" value={guild} onChange={e=>setGuild(e.target.value)} style={{maxWidth:260}}/><button disabled={busy||!status.discord_oauth_configured} className="action-button" onClick={()=>void connect()}>Connect Server</button>{status.discord_guild_id&&<button disabled={busy} className="danger-button" onClick={()=>void disconnect()}>Disconnect</button>}</div>}
 <small>Only a Discord server owner or member with Manage Server permission can authorize the connection.</small></div>
 {error&&<p className="error-message">{error}</p>}
 </div>;
}
