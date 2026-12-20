import { LogOut, UserCheck, UserX, KeyRound } from "lucide-react";
import { useDashboardTab } from "../services/useDashboardRoute";
import { ThemedSelect, ResponsiveTable } from "./UiControls";
import { useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import PlatformOperations from "./PlatformOperations";


type Row = { [key: string]: string | number | boolean | null };
type Section = "staff" | "members" | "sessions" | "security" | "registration-security";
const PAGE = 50;
const columns: Record<Section, string[]> = {
  staff: ["id", "username", "role", "active", "sessions"],
  members: ["id", "discord_id", "kick_username", "rainbet_username", "status"],
  sessions: ["id", "account_id", "created_at", "expires_at"],
  "registration-security": ["event_type", "discord_id", "kick_username", "rainbet_username", "connection_ip", "created_at"],
  security: ["scope", "streamer_id", "account_id", "successful", "connection_ip", "created_at"],
};
const names: Record<string,string> = { streamer_name:"Streamer", association:"Member association", event_type:"Security event", id:"ID", username:"Username", role:"Role", active:"Active", sessions:"Sessions", discord_id:"Discord ID", kick_username:"Kick", rainbet_username:"Rainbet", status:"Status", account_id:"Account ID", streamer_id:"Streamer ID", scope:"Account type", successful:"Successful", connection_ip:"Connection IP", created_at:"Created", expires_at:"Expires" };
const display = (v: Row[string] | undefined) => v == null ? "Unavailable" : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v);

const formatCell = (key: string, value: Row[string] | undefined) => {
  if (value != null && (key === "created_at" || key === "expires_at")) {
    const date=new Date(String(value)); return Number.isNaN(date.getTime()) ? display(value) : date.toLocaleString();
  }
  if (key === "event_type" && value) {
    const vpn: Record<string,string> = {vpn_check_clear:"No VPN/proxy/Tor detected",vpn_check_hosting:"Hosting network (VPN not confirmed)",vpn_check_detected:"VPN/proxy/Tor detected",vpn_check_uncertain:"VPN check: uncertain",vpn_check_unavailable:"VPN check unavailable",vpn_retry_required:"VPN retry required"};
    return vpn[String(value)] || String(value).replaceAll("_", " ");
  }
  return display(value);
};

export type OwnerWorkspace = "streamer" | "staff" | "community" | "security" | "network";
const sectionLabels:Record<Section,string>={staff:"Staff accounts",members:"Community members",sessions:"Active sessions",security:"Login security","registration-security":"Registration events"};
const workspaceLabels:Record<OwnerWorkspace,string>={streamer:"Streamer service controls",staff:"Staff management",community:"Community",security:"Security Center",network:"Network Intelligence"};
const isDetection=(r:Row)=>String(r.event_type??"").startsWith("vpn_");
export default function PlatformControl({workspace="streamer"}:{workspace?:OwnerWorkspace}) {
  const [tenants,setTenants]=useState<Row[]>([]);
  const [tenantTotal,setTenantTotal]=useState(0);
  const [tenantOffset,setTenantOffset]=useState(0);
  const [selected,setSelected]=useState<number|null>(null);
  const [localSection,setLocalSection]=useState<Section>(workspace==="community"?"members":workspace==="network"?"registration-security":"staff");
  const [securitySection,setSecuritySection]=useDashboardTab<Section>("security","security");
  const section=workspace==="security"?securitySection:localSection;
  const setSection=(value:Section)=>{if(workspace==="security")setSecuritySection(value);else setLocalSection(value);};
  const [offset,setOffset]=useState(0);
  const [rows,setRows]=useState<Row[]>([]);
  const [total,setTotal]=useState(0);
  const [ipStatus,setIpStatus]=useState<string>("unknown");
  const [loading,setLoading]=useState(false);
  const [error,setError]=useState("");
  const [revision,setRevision]=useState(0);
  const [action,setAction]=useState<{path:string; label:string; active?:boolean; reset?:boolean}|null>(null);
  const [password,setPassword]=useState("");
  const [newPassword,setNewPassword]=useState("");
  const [message,setMessage]=useState("");
  const [busy,setBusy]=useState(false);
  const [managementOpen,setManagementOpen]=useState(false);
  const [networkView,setNetworkView]=useDashboardTab<"connections"|"detections">("network","connections");
  const [,setServiceTab]=useDashboardTab("operation","service");
  const [search,setSearch]=useState("");
  const [loadedKey,setLoadedKey]=useState("");
  const queryKey=JSON.stringify([selected,section,offset,revision]);
  const currentRecords=loadedKey===queryKey;
  const allCommunities=workspace==="community"&&section==="members"&&selected===null;
  const selectedRecord=tenants.find(t=>Number(t.id)===selected);
  const managementDialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{const node=managementDialog.current;if(!managementOpen||!node)return;const previous=document.activeElement instanceof HTMLElement?document.activeElement:null;node.showModal();return()=>{if(node.open)node.close();if(previous?.isConnected)previous.focus();};},[managementOpen]);
  const dismissManagement=()=>{if(busy)return;setManagementOpen(false);setAction(null);setPassword("");setNewPassword("");};
  useEffect(()=>{let live=true;api.get("/platform/control/hierarchy",{params:{offset:tenantOffset,limit:PAGE}}).then(r=>{if(live){setTenants(r.data.streamers);setTenantTotal(r.data.total);}}).catch(()=>{if(live)setError("Could not load streamer directory.");});return()=>{live=false;};},[tenantOffset,revision]);
  useEffect(()=>{let live=true;setLoadedKey("");setRows([]);setTotal(0);setError("");setAction(null);setPassword("");setNewPassword("");if(workspace==="streamer"||(selected===null&&section!=="security"&&!allCommunities)){setLoading(false);return;}
    setLoading(true);const path=section==="security"?"/platform/control/security":allCommunities?"/platform/control/community/members":`/platform/control/streamers/${selected}/${section}`;
    api.get(path,{params:{offset,limit:PAGE,...(section==="security"&&selected!==null?{streamer_id:selected}:{})}}).then(r=>{if(live){setRows(r.data[section==="security"?"events":section]||[]);setTotal(r.data.total);setIpStatus(r.data.ip_status??"unknown");setLoadedKey(queryKey);}}).catch(()=>{if(live){setError("Could not load restricted records.");setLoadedKey(queryKey);}}).finally(()=>{if(live)setLoading(false);});return()=>{live=false;};
  },[selected,section,offset,revision,queryKey,workspace,allCommunities]);
  async function execute(){if(!action||!password||busy)return;setBusy(true);setError("");try{await api.post(action.path,{password,...(action.active===undefined?{}:{active:action.active}),...(action.reset?{new_password:newPassword}:{})});setAction(null);setMessage("Action completed.");setRevision(v=>v+1);}catch(e){const status=(e as {response?:{status?:number}}).response?.status;setError(status===409?"Cannot disable the last active streamer owner. Use service suspension instead.":"Action failed. Verify your owner password and current session.");}finally{setBusy(false);setPassword("");setNewPassword("");}}
  const choose=(id:number|null,s:Section,open=true)=>{if(busy)return;if(workspace==="streamer"&&id!==selected)setServiceTab("service");setManagementOpen(open);setSelected(id);setSection(s);setOffset(0);setAction(null);setPassword("");setNewPassword("");setMessage("");};
  const networkRecords=section==="registration-security";
  const visibleColumns=networkRecords?(workspace==="network"?(networkView==="detections"?["event_type","association","created_at"]:["discord_id","kick_username","rainbet_username","connection_ip","event_type","created_at"]):["event_type","discord_id","kick_username","rainbet_username","created_at"]):allCommunities?["streamer_name",...columns.members]:columns[section];
  const association=(r:Row)=>[r.kick_username,r.rainbet_username,r.discord_id].filter(v=>v!==null&&v!==undefined&&v!=="").map(String).join(" · ")||"Anonymous · association not stored";
  const visibleRows=rows.filter(r=>!networkRecords||(workspace==="network"?(networkView==="detections"?isDetection(r):!isDetection(r)&&r.connection_ip!=null&&!/^(?:not stored|unavailable|unknown|)$/i.test(String(r.connection_ip).trim())):!isDetection(r))).filter(r=>!search.trim()||visibleColumns.some(c=>(c==="association"?association(r):formatCell(c,r[c])).toLowerCase().includes(search.trim().toLowerCase())));
  const records=<>
    {networkRecords&&<div className="nv-info-panel">{workspace==="network"?networkView==="detections"?"Network assessments are intentionally anonymous in existing records. Only associations explicitly returned by the service are displayed. Hosting is not proof of VPN use.":"Recorded connection events only, not a list of all members. IP capture requires separate activation and verified proxy configuration.":"Registration events are separate from network detection history. Identity mismatch and duplicate details require manual review, not alt-account classification."} Results are filtered within each server-paginated source page; other pages may contain matches.</div>}
        {section==="security"&&<p>Login records are retained for 30 days. {loading||!currentRecords||error?"Connection IP capture status unavailable.":ipStatus==="disabled"?"Connection IP capture is disabled by configuration. Verify trusted ingress before enabling it.":ipStatus==="configuration_error"?"Connection IP capture configuration is incomplete or invalid.":ipStatus==="configured_unverified"?"Connection IP capture is configured. A recorded address indicates capture, not independent proof of trusted ingress. In production, non-public addresses are not recorded for new events.":"Connection IP capture status unavailable."}</p>}
    {selected===null&&section!=="security"&&!allCommunities?<p>Select a streamer to inspect its directory.</p>:<>
      {loading||!currentRecords?<p>Loading…</p>:<div className="kcms-bounded-list" role="region" aria-label={section} tabIndex={0}><ResponsiveTable><thead><tr>{visibleColumns.map(c=><th key={c}>{names[c]||c}</th>)}{(section==="sessions"||section==="staff")&&<th>Action</th>}</tr></thead><tbody>{visibleRows.map(r=><tr key={String(r.id)}>{visibleColumns.map(c=><td key={c} className={c==="connection_ip"||c==="discord_id"?"owner-identifier":undefined}>{c==="association" ? association(r) : formatCell(c,r[c])}</td>)}{section==="sessions"&&<td><button type="button" className="danger-button" disabled={busy} onClick={()=>{setPassword("");setAction({path:`/platform/control/streamers/${selected}/sessions/${r.id}/revoke`,label:"Revoke session #"+r.id});}}>Revoke</button></td>}{section==="staff"&&<td><div className="table-actions sv-owner-staff-actions"><button type="button" aria-label="Force logout" title="Force logout" className="nv-neutral-button" disabled={busy||!r.sessions} onClick={()=>{setPassword("");setAction({path:`/platform/control/streamers/${selected}/staff/${r.id}/revoke-sessions`,label:"Sign out "+r.username});}}><LogOut size={17} aria-hidden="true"/></button> <button type="button" aria-label={r.active?"Disable":"Enable"} title={r.active?"Disable":"Enable"} className={r.active?"danger-button":"action-button"} disabled={busy} onClick={()=>{setPassword("");setAction({path:`/platform/control/streamers/${selected}/staff/${r.id}/status`,label:(r.active?"Disable ":"Enable ")+r.username,active:!r.active});}}>{r.active?<UserX size={17} aria-hidden="true"/>:<UserCheck size={17} aria-hidden="true"/>}</button> <button type="button" aria-label="Reset password" title="Reset password" className="nv-neutral-button" disabled={busy} onClick={()=>{setPassword("");setNewPassword("");setAction({path:`/platform/control/streamers/${selected}/staff/${r.id}/reset-password`,label:"Reset password for "+r.username,reset:true});}}><KeyRound size={17} aria-hidden="true"/></button></div></td>}</tr>)}</tbody></ResponsiveTable>{!visibleRows.length&&<p>No matching records on this source page.</p>}</div>}
      <div><button disabled={busy||loading||!currentRecords||offset===0} onClick={()=>setOffset(v=>Math.max(0,v-PAGE))}>Previous</button> <span>{total?offset+1:0}–{Math.min(offset+PAGE,total)} of {total} source records</span> <button disabled={busy||loading||!currentRecords||offset+PAGE>=total} onClick={()=>setOffset(v=>v+PAGE)}>Next</button></div>
    </>}
    {currentRecords&&action&&<form onSubmit={e=>{e.preventDefault();void execute();}}><h4>{action.label}</h4><label>Confirm Platform Owner password<input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required /></label>{action.reset&&<label>New staff password (at least 12 characters)<input type="password" autoComplete="new-password" minLength={12} maxLength={256} required value={newPassword} onChange={e=>setNewPassword(e.target.value)}/></label>}<button type="submit" disabled={busy||!password||(action.reset&&newPassword.length<12)}>Confirm</button><button type="button" disabled={busy} onClick={()=>{setAction(null);setPassword("");setNewPassword("");}}>Cancel</button></form>}
  </>;
  const title=workspaceLabels[workspace];
  return <div className="content-card kcms-owner-control nv-owner-workspace">
    <div className="section-heading"><div><h3>{title}</h3><p>{workspace==="streamer"?"Manage service policy for an individual streamer.":workspace==="community"?"View all registered communities or select an individual streamer.":"Restricted platform administration. Select a streamer to view its records."}</p></div><button type="button" className="nv-neutral-button" disabled={busy||loading} onClick={()=>setRevision(v=>v+1)}>Refresh</button></div>
    {error&&!managementOpen&&<p role="alert" className="error-message">{error}</p>}{message&&!managementOpen&&<p role="status">{message}</p>}
    {workspace==="security"&&<div className="nv-tabs" aria-label="Security sections">{(["security","sessions","registration-security"] as Section[]).map(s=><button type="button" key={s} aria-pressed={section===s} disabled={busy} onClick={()=>{choose(s==="security"?null:selected,s,false);setSearch("");}}>{sectionLabels[s]}</button>)}</div>}
    {workspace==="network"&&<div className="nv-tabs" aria-label="Network sections"><button type="button" aria-pressed={networkView==="connections"} onClick={()=>{setNetworkView("connections");setSearch("");setOffset(0);}}>Recorded member connections</button><button type="button" aria-pressed={networkView==="detections"} onClick={()=>{setNetworkView("detections");setSearch("");setOffset(0);}}>Detection history</button></div>}
    <div className="nv-tenant-picker"><label>Streamer<ThemedSelect disabled={busy||managementOpen} value={selected===null?"":String(selected)} onChange={e=>{choose(e.target.value?Number(e.target.value):null,section,false);setSearch("");}}><option value="">{workspace==="security"&&section==="security"?"All dashboard accounts":workspace==="community"?"All streamers":"Select a streamer"}</option>{selected!==null&&!selectedRecord&&<option value={selected}>Streamer #{selected}</option>}{tenants.map(t=><option key={String(t.id)} value={String(t.id)}>{display(t.name)} · {display(t.slug)}</option>)}</ThemedSelect></label><div className="nv-pagination"><button type="button" disabled={busy||tenantOffset===0} onClick={()=>setTenantOffset(v=>Math.max(0,v-PAGE))}>Previous streamers</button><span>{tenantTotal?tenantOffset+1:0}–{Math.min(tenantOffset+PAGE,tenantTotal)} of {tenantTotal}</span><button type="button" disabled={busy||tenantOffset+PAGE>=tenantTotal} onClick={()=>setTenantOffset(v=>v+PAGE)}>Next streamers</button></div></div>
    {selectedRecord&&<div className="nv-control-metrics">{[["Service",selectedRecord.active?"Active":"Suspended"],["Staff",display(selectedRecord.staff)],["Community",display(selectedRecord.members)],["Kick",selectedRecord.kick_configured?"Configured":"Not connected"],["Discord",selectedRecord.discord_configured?"Configured":"Not configured"]].map(([label,value])=><div key={label}><small>{label}</small><strong>{value}</strong></div>)}</div>}
    {workspace==="streamer"?<PlatformOperations key={selected??"platform"} scope="streamer" selected={selected} selectedName={selectedRecord?.name as string|undefined} onChanged={()=>setRevision(v=>v+1)}/>:<>
      <div className="nv-record-toolbar"><label>Search this page<input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search loaded records"/></label>{(selected!==null||section==="security"||allCommunities)&&<button type="button" className="nv-neutral-button" disabled={busy} onClick={()=>setManagementOpen(true)}>Open records in modal</button>}</div>
      {managementOpen?<dialog ref={managementDialog} className="nv-dialog nv-management-dialog" aria-labelledby="nv-management-title" onCancel={e=>{e.preventDefault();dismissManagement();}}><header className="nv-management-header"><div><h2 id="nv-management-title">{workspace==="network"?networkView==="connections"?"Recorded connections":"Detection history":sectionLabels[section]}</h2><small>{selected===null?"Platform-wide":display(selectedRecord?.name??selected)}</small></div><button type="button" className="nv-neutral-button" disabled={busy} onClick={dismissManagement}>Close</button></header>{error&&<p role="alert" className="error-message">{error}</p>}{message&&<p role="status">{message}</p>}{records}</dialog>:records}
    </>}
    {workspace==="security"&&<section className="nv-platform-operations"><PlatformOperations scope="security" selected={null} onChanged={()=>setRevision(v=>v+1)}/></section>}
  </div>;
}
