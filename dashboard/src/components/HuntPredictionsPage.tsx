import { useLocation, useNavigate } from "react-router-dom";
import { routePath } from "../services/dashboardRoutes";
import { ThemedSelect } from "./UiControls";
import MessagePreview from "./MessagePreview";
import { useEffect, useState } from "react";
import { api } from "../services/api";
import HuntPredictionsPanel from "./HuntPredictionsPanel";
import ActiveNotificationMessage, { PREDICTION_DEFAULT } from "./ActiveNotificationMessage";

type Hunt = {id:number;title:string;status:string};
type Channel = {id:string;name:string};
function errorOf(e:unknown){const r=e as {response?:{data?:{detail?:string}}};const detail: unknown = r?.response?.data?.detail;
return typeof detail==="string"
  ? detail
  : Array.isArray(detail)
    ? detail.map((x: {msg?: string})=>typeof x?.msg==="string"?x.msg:"Validation error").join("; ")
    : "Request failed.";}

export function PredictionChannelSettings(){
  const [channel,setChannel]=useState("");
  const [template,setTemplate]=useState("");
  const [savedTemplate,setSavedTemplate]=useState<string|null>(null);
  const [channels,setChannels]=useState<Channel[]>([]);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  useEffect(()=>{void api.get("/bonus-hunts/prediction-settings").then(r=>{setChannel(r.data.channel_id||"");setTemplate(r.data.message_template||"");setSavedTemplate(r.data.message_template||"");}).catch(e=>setNotice(errorOf(e)));
    void api.get("/giveaways/notification-channels").then(r=>setChannels(r.data.channels??[])).catch(()=>setChannels([]));},[]);
  async function save(){setBusy(true);setNotice("");try{await api.put("/bonus-hunts/prediction-settings",{channel_id:channel,message_template:template});setSavedTemplate(template.trim());setNotice("Prediction channel saved.");}catch(e){setNotice(errorOf(e));}finally{setBusy(false);}}
  return <section className="content-card"><div className="section-heading"><div><h3>Discord Prediction Settings</h3><p>Save the channel, then run /setup_predictions there as a Discord administrator. Publish a planned hunt to open guesses.</p></div></div>
    <div className="kcms-notification-form"><label>Prediction channel {channels.length>0?<ThemedSelect value={channel} onChange={e=>setChannel(e.target.value)}><option value="">Select a channel</option>{channel&&!channels.some(x=>x.id===channel)&&<option value={channel}>Saved channel (unavailable)</option>}{channels.map(x=><option key={x.id} value={x.id}>#{x.name}</option>)}</ThemedSelect>:<input value={channel} onChange={e=>setChannel(e.target.value)} placeholder="Discord channel ID" />}</label>
    <ActiveNotificationMessage saved={savedTemplate} fallback={PREDICTION_DEFAULT} note="Highest X includes the x suffix; unusually long messages may fall back to the original summary." />
    <label>Winner announcement (empty = default)<textarea rows={4} maxLength={1200} value={template} onChange={e=>setTemplate(e.target.value)}/><small>{"{hunt}, {balance}, {highest_x}, {balance_winners}, {highest_x_winners}"}</small></label>
    <MessagePreview message={template} fallback={PREDICTION_DEFAULT}/><div className="kcms-notification-actions"><button type="button" className="secondary-button kcms-notification-restore" disabled={busy} onClick={()=>{setTemplate("");setNotice("Default selected. Save Prediction Settings to apply.");}}>Restore default</button><button className="action-button nv-compact-save" disabled={busy||!/^[0-9]{17,20}$/.test(channel)} onClick={()=>void save()}>Save Prediction Settings</button></div></div>{notice&&<p role="status">{notice}</p>}</section>;
}

export default function HuntPredictionsPage(){
  const [hunts,setHunts]=useState<Hunt[]>([]);
  const location=useLocation(), navigate=useNavigate();
  const huntParam=new URLSearchParams(location.search).get("hunt")??"";
  const selected=/^[1-9]\d{0,15}$/.test(huntParam)?huntParam:"";
  const setSelected=(value:string)=>{const params=new URLSearchParams(location.search);if(value)params.set("hunt",value);else params.delete("hunt");void navigate({pathname:routePath("streamer","predictions"),search:params.toString()});};
  const [notice,setNotice]=useState("");
  const [loading,setLoading]=useState(false);
  async function load(){setLoading(true);try{const r=await api.get("/bonus-hunts");setHunts(r.data.hunts??[]);setNotice("");}catch(e){setNotice(errorOf(e));}finally{setLoading(false);}}
  useEffect(()=>{void load();},[]);
  const hunt=hunts.find(h=>String(h.id)===selected);
  return <div className="b12-page"><div className="welcome kcms-compact-welcome"><div className="eyebrow">COMMUNITY / DISCORD GAMES</div><h2>Discord Predictions</h2></div>
    <section className="content-card"><div className="section-heading"><div><h3>Choose a hunt</h3></div><button className="nv-neutral-button" onClick={()=>void load()} disabled={loading}>Refresh hunts</button></div>
      <div className="b12-create-fields"><label>Bonus Hunt<ThemedSelect value={selected} onChange={e=>setSelected(e.target.value)}><option value="">Select a hunt</option>{hunts.map(h=><option key={h.id} value={String(h.id)}>{h.title} ({h.status})</option>)}</ThemedSelect></label></div>{notice&&<p role="alert">{notice}</p>}</section>
    {hunt&&<HuntPredictionsPanel key={hunt.id} huntId={hunt.id} huntTitle={hunt.title}/>}
  </div>;
}
