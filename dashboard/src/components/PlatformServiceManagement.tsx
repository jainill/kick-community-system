import { useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { ResponsiveTable } from "./UiControls";
import { uiConfirm } from "./UiDialog";

type Service = "backend" | "nginx" | "discord" | "tunnel";
type Action = "restart" | "start" | "stop" | "check" | "recover";
type Job = {id:string; action:Action; target:Service|"all"; status:string; created:number; finished?:number; message?:string};
type Observation = {services?:Record<Service,{state:string;pid:number|null;uptime:string|null}>;resources?:{memory_bytes:number|null;memory_limit_bytes:number|null;cpu_quota:number|null;cpu_usage_percent:number|null;disk_used_bytes:number|null;disk_total_bytes:number|null}; backend_ready?:boolean;private_ready?:boolean;public_ready?:boolean;recovering?:boolean};
type Status = {available:boolean;reason?:string;discord_desired?:boolean;job?:Job|null;history?:Job[];heartbeat?:number;snapshot?:Observation;recovery?:{status:string;message:string;finished:number}|null};
const names:Record<Service,string> = {backend:"Backend",nginx:"Nginx",discord:"Discord bot",tunnel:"Cloudflare tunnel"};
const size=(bytes:number|null|undefined)=>bytes==null?"Unavailable":(bytes/1048576).toFixed(1)+" MiB";
const ready=(value:boolean|undefined)=>value===undefined?"Unavailable":value?"Ready":"Not ready";
const time=(seconds:number|undefined)=>seconds?new Date(seconds*1000).toLocaleString():"—";

export default function PlatformServiceManagement(){
  const [data,setData]=useState<Status|null>(null);
  const [password,setPassword]=useState("");
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [online,setOnline]=useState(false);
  const [busy,setBusy]=useState(false);
  const inFlight=useRef(false);
  const mounted=useRef(false);
  const waiting=useRef(false);
  useEffect(()=>{
    mounted.current=true;
    let active=true;
    let timer:ReturnType<typeof setTimeout>|undefined;
    const abort=new AbortController();
    async function poll(){
      try{
        const result=await api.get<Status>("/platform/control/services",{signal:abort.signal,timeout:15000});
        if(!active)return;
        setData(result.data);setOnline(true);
        if(result.data.job||result.data.history?.length)waiting.current=false;
      }catch{if(active)setOnline(false);}
      finally{if(active)timer=setTimeout(poll,waiting.current?3000:7000);}
    }
    void poll();
    return()=>{active=false;mounted.current=false;abort.abort();if(timer!==undefined)clearTimeout(timer);};
  },[]);
  const snapshot=data?.snapshot;
  const recent=data?.history||[];
  const blocked=!online||!data?.available||!!data.job||!!snapshot?.recovering||busy||!password;
  async function request(action:Action,target:Service|"all"){
    if(blocked||inFlight.current)return;
    inFlight.current=true;setBusy(true);setError("");setNotice("");
    try{
      const label=target==="all"?"managed services":names[target];
      const explanation=action==="restart"?"This may briefly interrupt StreamVolt. The independent controller continues while the dashboard is offline. ":action==="stop"?"Discord commands, notifications and predictions will pause until you start Discord again. ":"";
      if(!await uiConfirm(explanation+action.charAt(0).toUpperCase()+action.slice(1)+" "+label+"?"))return;
      if(!mounted.current)return;
      waiting.current=true;
      const result=await api.post<Job>("/platform/control/services/jobs",{action,target,password},{timeout:20000});
      if(!mounted.current)return;
      setData(prev=>prev?{...prev,job:result.data}:prev);
      setNotice("Request accepted. Follow its result below; temporary disconnections during restart are expected.");
    }catch{
      if(mounted.current)setError("Request not confirmed. Check latest job and history before retrying; verify owner password and controller status.");
    }finally{
      inFlight.current=false;
      if(mounted.current){setPassword("");setBusy(false);}
    }
  }
  return <div className="owner-service-compact">
    <h4>Service management</h4>
    <p>Manage the four application processes. This does not shut down the hosting instance, restart the managed database, or install updates.</p>
    {!online&&<p role="status">{data?"Connection interrupted. Last known status below; waiting to reconnect.":"Waiting for controller status…"}</p>}
    {online&&!data?.available&&<p role="status">{data?.reason||"Controller is busy or its heartbeat is stale. No new operation can be submitted."}</p>}
    {data?.heartbeat? <p>Last observation: {time(data.heartbeat)}</p>:null}
    {snapshot&&<>
      <div className="owner-health-grid">
        <div><small>Backend</small><strong>{ready(snapshot.backend_ready)}</strong></div>
        <div><small>Private proxy</small><strong>{ready(snapshot.private_ready)}</strong></div>
        <div><small>Public HTTPS</small><strong>{ready(snapshot.public_ready)}</strong></div>
        <div><small>Container memory</small><strong>{size(snapshot.resources?.memory_bytes)} / {size(snapshot.resources?.memory_limit_bytes)}</strong></div>
        <div><small>CPU usage (of quota)</small><strong>{snapshot.resources?.cpu_usage_percent==null?"Unavailable":snapshot.resources.cpu_usage_percent+"%"}</strong></div>
        <div><small>CPU quota</small><strong>{snapshot.resources?.cpu_quota==null?"Unavailable":snapshot.resources.cpu_quota+" vCPU"}</strong></div>
        <div><small>Filesystem usage</small><strong>{size(snapshot.resources?.disk_used_bytes)} / {size(snapshot.resources?.disk_total_bytes)}</strong></div>
      </div>
      <div className="kcms-bounded-list"><ResponsiveTable><thead><tr><th>Process</th><th>Status</th><th>Uptime</th><th>Action</th></tr></thead><tbody>
        {(Object.keys(names) as Service[]).map(key=><tr key={key}><td>{names[key]}</td><td>{snapshot.services?.[key]?.state||"Unknown"}{key==="discord"&&data?.discord_desired===false?" · intentional hold":""}</td><td>{snapshot.services?.[key]?.uptime||"—"}</td><td><div className="sv-compact-actions">
          <button disabled={blocked||(key==="discord"&&!data?.discord_desired)} onClick={()=>void request("restart",key)}>Restart</button>
          {key==="discord"&&<button disabled={blocked} onClick={()=>void request(data?.discord_desired?"stop":"start","discord")}>{data?.discord_desired?"Stop":"Start"}</button>}
        </div></td></tr>)}
      </tbody></ResponsiveTable></div>
    </>}
    <p>Automatic recovery starts stopped required processes and respects the Discord hold. A running process is not proof of a live Kick or Discord connection.</p>
    <form onSubmit={e=>e.preventDefault()}>
      <label>Confirm Platform Owner password<input type="password" autoComplete="current-password" maxLength={256} value={password} onChange={e=>setPassword(e.target.value)} disabled={busy}/></label>
      <div className="owner-tabs">
        <button type="button" disabled={blocked} onClick={()=>void request("check","all")}>Validate deployment</button>
        <button type="button" disabled={blocked} onClick={()=>void request("recover","all")}>Recover stopped services</button>
        <button type="button" disabled={blocked} onClick={()=>void request("restart","all")}>Restart managed services</button>
      </div>
    </form>
    {error&&<p role="alert" className="error-message">{error}</p>}
    {notice&&<p role="status">{notice}</p>}
    {data?.job&&<p role="status">Operation {data.job.action} · {data.job.target} · {data.job.status}</p>}
    {snapshot?.recovering&&<p role="status">Automatic recovery in progress.</p>}
    {data?.recovery&&<p>Last automatic recovery: {data.recovery.status} · {time(data.recovery.finished)}. {data.recovery.message}</p>}
    <h4>Recent operations</h4>
    {recent.length===0?<p>No operations recorded.</p>:<div className="kcms-bounded-list"><ResponsiveTable><thead><tr><th>Operation</th><th>Result</th><th>Time</th><th>Details</th></tr></thead><tbody>{recent.map(job=><tr key={job.id}><td>{job.action} · {job.target}</td><td>{job.status}</td><td>{time(job.finished||job.created)}</td><td>{job.message||"—"}</td></tr>)}</tbody></ResponsiveTable></div>}
  </div>;
}
