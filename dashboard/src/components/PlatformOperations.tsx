import { useNavigate } from "react-router-dom";
import { useDashboardTab } from "../services/useDashboardRoute";
import { ResponsiveTable } from "./UiControls";
import GiveawayEngine from "./GiveawayEngine";
import PlatformKickBot from "./PlatformKickBot";
import PlatformServiceManagement from "./PlatformServiceManagement";
import AnimatedValue from "./AnimatedValue";
import { uiConfirm } from "./UiDialog";
import { useEffect, useState } from "react";
import PlatformCentral from "./PlatformCentral";
import { api } from "../services/api";

type Plan = {name:string;expires_at:string|null;expired:boolean;auto_suspend:boolean};
type Policy = {disabled_sections:string[];maintenance:boolean};
const liveOptions = [["points-shop","Points & Shop"],["slot-queue","Slot Queue"],["giveaways","Giveaways"],["predictions","Predictions"],["commands","Custom Commands & Timers"]];
const featureOptions = [["giveaways","Giveaways"],["points-shop","Points & Shop"],["slot-queue","Slot Queue"],["bonus-hunts","Bonus Hunts"],["predictions","Predictions"],["tournaments","Tournaments"],["commands","Commands & Timers"]];
type Health = Record<string,string|number>;
type Audit = {id:number;action:string;streamer_id:number|null;target_type:string|null;target_id:string|null;created_at:string};
type Backup = {archive:string;batch:string;bytes:number;modified_at:string};
type Alerts = {failed_logins:number;registration_total:number;registration_events:{event:string;streamer_id:number;created_at:string}[]};
const dateText=(value:string|null|undefined)=>value?new Date(value).toLocaleString():"Not set";
const toInput=(value:string|null|undefined)=>{if(!value)return "";const d=new Date(value);return new Date(d.getTime()-d.getTimezoneOffset()*60000).toISOString().slice(0,16);};
const nice=(key:string)=>key.replaceAll("_"," ");
export type OperationScope = "platform" | "streamer" | "security" | "backups" | "settings";
const operationGroups = [{label:"Selected streamer controls",items:[["service","Service plan & expiry"],["policy","Dashboard access"],["live","Live integrations"]]},{label:"Platform monitoring",items:[["health","System health"],["services","Service management"],["alerts","Security alerts"],["audit","Audit center"],["backups","Backups"]]},{label:"Platform configuration",items:[["maintenance","Dashboard maintenance"],["announcements","Announcements"],["giveaway-engine","Giveaway Engine"],["kick-bot","Platform Kick Bot"]]}];
const scopeTabs: Record<OperationScope,string[]> = {platform:["health","services"],streamer:["service","policy","live"],security:["alerts","audit"],backups:["backups"],settings:["maintenance","announcements","giveaway-engine","kick-bot"]};
export default function PlatformOperations({selected,selectedName,onChanged,scope="platform"}:{selected:number|null;selectedName?:string;onChanged:()=>void;scope?:OperationScope}) {
  const [tab,setTab]=useDashboardTab("operation",scopeTabs[scope][0]);
  const navigate=useNavigate();
  const legacySettings=scope==="platform"&&(tab==="maintenance"||tab==="announcements");
  useEffect(()=>{if(legacySettings)void navigate(`/platform/settings/${tab}`,{replace:true});},[legacySettings,tab,navigate]);
  const [health,setHealth]=useState<Health>({}); const [backups,setBackups]=useState<Backup[]>([]);
  const [audit,setAudit]=useState<Audit[]>([]); const [auditTotal,setAuditTotal]=useState(0); const [page,setPage]=useState(0);
  const [alerts,setAlerts]=useState<Alerts|null>(null); const [plan,setPlan]=useState<Plan|null>(null);
  const [autoSuspend,setAutoSuspend]=useState(false); const [policy,setPolicy]=useState<Policy|null>(null);
  const [name,setName]=useState(""); const [expiry,setExpiry]=useState("");
  const [password,setPassword]=useState("");
  const [error,setError]=useState("");const [message,setMessage]=useState("");const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(false);const [revision,setRevision]=useState(0);
  useEffect(()=>{let live=true;setLoading(true);setError("");setMessage("");setPassword("");setPlan(null);setPolicy(null);setAutoSuspend(false);setHealth({});setBackups([]);setAudit([]);setAlerts(null);setName("");setExpiry("");
    const path=tab==="maintenance"||tab==="announcements"||tab==="giveaway-engine"||tab==="services"||tab==="kick-bot"?null:(tab==="policy"||tab==="live")?(selected===null?null:`/platform/control/streamers/${selected}/${tab==="live"?"live-features":"dashboard-policy"}`):tab==="service"?(selected===null?null:`/platform/control/streamers/${selected}/service-plan`):`/platform/control/operations/${tab}`;
    if(!path){setLoading(false);return;}
    api.get(path,{params:tab==="audit"?{offset:page*50,limit:50}:{}}).then(r=>{if(!live)return; const data=r.data;
      if(tab==="health")setHealth(data);else if(tab==="backups")setBackups(data.archives);else if(tab==="audit"){setAudit(data.events);setAuditTotal(data.total);}else if(tab==="alerts")setAlerts(data);else if(tab==="policy"||tab==="live")setPolicy(data);else if(tab==="service"){setPlan(data);setAutoSuspend(Boolean(data.auto_suspend));setName(data.name);setExpiry(toInput(data.expires_at));}
    }).catch(()=>{if(live)setError("Could not load this section.");}).finally(()=>{if(live)setLoading(false);});return()=>{live=false;};
  },[tab,selected,page,revision]);
  async function save(){if(selected===null||!password||busy)return;setBusy(true);setError("");setMessage("");try{
    const path=`/platform/control/streamers/${selected}/${tab==="service"?"service-plan":tab==="policy"?"dashboard-features":tab==="live"?"live-features":"announcement"}`;
    const payload=tab==="service"?{password,plan:{name:autoSuspend?name:plan?.name??"",expires_at:autoSuspend?(expiry===toInput(plan?.expires_at)?plan?.expires_at??null:expiry?new Date(expiry).toISOString():null):plan?.expires_at??null,auto_suspend:autoSuspend}}:{password,disabled_sections:policy?.disabled_sections};
    if(tab==="service"&&autoSuspend&&expiry&&new Date(expiry).getTime()<=Date.now()&&!await uiConfirm("This expired plan will suspend the selected streamer immediately. Continue?"))return;
    
    const res=await api.post(path,payload);if(tab==="service"){setPlan(res.data);setAutoSuspend(Boolean(res.data.auto_suspend));setName(res.data.name);setExpiry(toInput(res.data.expires_at));}if(tab==="policy"||tab==="live")setPolicy(res.data);setMessage("Saved successfully.");onChanged();
    }catch{setError("Save failed. Check your password and values.");}finally{setPassword("");setBusy(false);}}
  async function exportMembers(){if(selected===null||busy)return;setBusy(true);setError("");try{const r=await api.post(`/platform/streamers/${selected}/community/export`,{}, {responseType:"blob"});const url=URL.createObjectURL(r.data);const a=document.createElement("a");a.href=url;a.download=`kcms-community-${selected}.csv`;a.click();URL.revokeObjectURL(url);setMessage("Community export downloaded.");}catch{setError("Community export failed.");}finally{setBusy(false);}}
  const needsTenant=tab==="service"||tab==="policy"||tab==="live";
  return <section className="owner-operations">
    <div className="section-heading"><h4>{scope==="streamer"?selected===null?"Service controls":`Service controls · ${selectedName||`Streamer #${selected}`}`:scope==="security"?"Platform monitoring":scope==="backups"?"Backup archive catalog":scope==="settings"?"Platform configuration":"Platform Control Center"}</h4><button disabled={loading||busy} onClick={()=>setRevision(v=>v+1)}>Refresh section</button></div>
    <div className="nv-operation-groups">{operationGroups.map(group=>({...group,items:group.items.filter(([key])=>scopeTabs[scope].includes(key))})).filter(group=>group.items.length>0).map(group=><div key={group.label}><small>{group.label}</small><div className="owner-tabs">{group.items.map(([key,label])=><button key={key} aria-pressed={tab===key} disabled={busy} onClick={()=>{setTab(key);setPage(0);}}>{label}</button>)}</div></div>)}</div>
    {error&&<p role="alert" className="error-message">{error}</p>}{message&&<p role="status">{message}</p>}
    {loading?<p>Loading…</p>:needsTenant&&selected===null?<p>Select a streamer to manage its service.</p>:<>
    {tab==="health"&&<><div className="owner-health-grid">{Object.entries(health).map(([key,value])=><div key={key}><small>{nice(key)}</small><strong>{typeof value==="number"&&Number.isInteger(value)?<AnimatedValue value={value}/>:value}</strong></div>)}</div><p>Failure counts cover the last 24 hours. Kick and Discord configuration counts are not live connection probes.</p></>}
    {scope==="platform"&&tab==="services"&&<PlatformServiceManagement key={revision}/>}
    {tab==="alerts"&&alerts&&<><p>Last 24 hours: {alerts.failed_logins} failed dashboard logins · {alerts.registration_total} registration security events. These are event alerts, not classifications of people.</p><div className="kcms-bounded-list"><ResponsiveTable><thead><tr><th>Event</th><th>Streamer</th><th>Time</th></tr></thead><tbody>{alerts.registration_events.map((r,i)=><tr key={i}><td>{nice(r.event)}</td><td>{r.streamer_id}</td><td>{dateText(r.created_at)}</td></tr>)}</tbody></ResponsiveTable></div></>}
    {tab==="audit"&&<><div className="kcms-bounded-list"><ResponsiveTable><thead><tr><th>Action</th><th>Streamer</th><th>Target</th><th>Time</th></tr></thead><tbody>{audit.map(r=><tr key={r.id}><td>{nice(r.action)}</td><td>{r.streamer_id??"Platform"}</td><td>{r.target_type||""} {r.target_id||""}</td><td>{dateText(r.created_at)}</td></tr>)}</tbody></ResponsiveTable></div><div className="owner-tabs"><button disabled={page===0} onClick={()=>setPage(p=>p-1)}>Previous</button><span>{auditTotal?page*50+1:0}–{Math.min(page*50+50,auditTotal)} of {auditTotal}</span><button disabled={(page+1)*50>=auditTotal} onClick={()=>setPage(p=>p+1)}>Next</button></div></>}
    {tab==="backups"&&<><p>Read-only local database archive catalog. Availability does not prove a successful restore.</p><div className="kcms-bounded-list"><ResponsiveTable><thead><tr><th>Batch</th><th>Archive</th><th>Size</th><th>Modified</th></tr></thead><tbody>{backups.map(r=><tr key={`${r.batch}/${r.archive}`}><td>{r.batch}</td><td>{r.archive}</td><td>{(r.bytes/1024).toFixed(1)} KB</td><td>{dateText(r.modified_at)}</td></tr>)}</tbody></ResponsiveTable></div>{backups.length===0&&<p>No local database archives found.</p>}</>}
    {tab==="service"&&plan&&<form className="owner-service-compact" onSubmit={e=>{e.preventDefault();void save();}}>
      <h4>Service Plan & Expiration · {selectedName||`Streamer #${selected}`}</h4>
      <div className="owner-service-mode" role="group" aria-label="Service management mode">
        <button type="button" aria-pressed={!autoSuspend} onClick={()=>setAutoSuspend(false)} disabled={busy}>Manual</button>
        <button type="button" aria-pressed={autoSuspend} onClick={()=>setAutoSuspend(true)} disabled={busy}>Automatic</button>
      </div>
      {autoSuspend?<><div className="owner-service-fields">
        <label>Plan name<input value={name} maxLength={80} onChange={e=>setName(e.target.value)}/></label>
        <label>Expiration (local time)<input type="datetime-local" required value={expiry} onChange={e=>setExpiry(e.target.value)}/></label>
      </div><p>{plan.expired?"Saved expiration has passed. ":""}Service automatically suspends when the saved plan expires.</p></>:<p>Manage activation and suspension manually. Saved plan details are retained.</p>}
      <p>Renew and use Streamers → Reactivate to restore a suspended service. Switching modes never reactivates service automatically.</p>
      <div className="owner-service-confirm"><label>Confirm owner password<input type="password" autoComplete="current-password" value={password} required onChange={e=>setPassword(e.target.value)}/></label><button disabled={busy||!password||(autoSuspend&&!expiry)}>Save settings</button></div>
    </form>}
    {tab==="policy"&&policy&&<form className="owner-service-compact owner-access-compact" onSubmit={e=>{e.preventDefault();void save();}}><h4>Dashboard access · {selectedName||`Streamer #${selected}`}</h4><p>Restrictions apply to all streamer dashboard roles, including Owner. They do not disable live Kick or Discord features.</p><div className="owner-feature-grid">{featureOptions.map(([key,label])=><label key={key} className="owner-check"><input type="checkbox" role="switch" checked={!policy.disabled_sections.includes(key)} onChange={e=>setPolicy({...policy,disabled_sections:e.target.checked?policy.disabled_sections.filter(v=>v!==key):[...policy.disabled_sections,key]})}/> Allow {label}</label>)}</div><p>Maintenance is managed in the separate Dashboard Maintenance tab.</p><label>Confirm owner password<input type="password" autoComplete="current-password" value={password} required onChange={e=>setPassword(e.target.value)}/></label><button disabled={busy||!password}>Save access policy</button></form>}
    {tab==="live"&&policy&&<form className="owner-service-compact owner-access-compact" onSubmit={e=>{e.preventDefault();void save();}}><h4>Live integrations · {selectedName||`Streamer #${selected}`}</h4><p>Pause new Kick and Discord activity for the selected features. Previously earned rewards and queued notifications remain intact. Dashboard permissions are configured separately.</p><div className="owner-feature-grid">{liveOptions.map(([key,label])=><label key={key} className="owner-check"><input type="checkbox" role="switch" checked={!policy.disabled_sections.includes(key)} onChange={e=>setPolicy({...policy,disabled_sections:e.target.checked?policy.disabled_sections.filter(v=>v!==key):[...policy.disabled_sections,key]})}/> Allow {label}</label>)}</div><label>Confirm owner password<input type="password" autoComplete="current-password" value={password} required onChange={e=>setPassword(e.target.value)}/></label><button disabled={busy||!password}>Save live policy</button></form>}
    {tab==="giveaway-engine"&&<GiveawayEngine key={revision}/>}
    {scope==="settings"&&tab==="kick-bot"&&<PlatformKickBot key={revision}/>}
    {scope==="settings"&&(tab==="announcements"||tab==="maintenance")&&<PlatformCentral key={`${tab}-${revision}`} mode={tab}/>}
    </>}
    {scope==="streamer"&&selected!==null&&<button disabled={busy} onClick={()=>void exportMembers()}>Export selected community (CSV)</button>}
  </section>;
}
