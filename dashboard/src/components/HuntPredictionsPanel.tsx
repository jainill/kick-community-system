import { useDashboardTab } from "../services/useDashboardRoute";
import { ResponsiveTable } from "./UiControls";
import AnimatedValue from "./AnimatedValue";
import { uiConfirm } from "./UiDialog";
import { useEffect, useState } from "react";
import { api } from "../services/api";
import { useRequestGate } from "./useRequestGate";

const formatPrediction = (value: string | number | null | undefined) => {
  if (value === null || value === undefined || value === "") return "—";
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(2) : "—";
};
type Guess = { discord_user_id: string; display_name?: string; category: "balance" | "highest_x"; value: string };
type Prediction = { id:number; status:string; channel_id:string; message_id:string|null; last_error:string|null; final_balance:string|null; final_highest_x:string|null };
type Winner = {discord_user_id:string; guess:string; difference:string; display_name?:string; rainbet_username?:string|null};
type Data = { event:Prediction|null; guesses:Guess[]; winners:null|{ balance:Winner[]; highest_x:Winner[] } };
const number2 = /^\d+(?:\.\d{1,2})?$/;

export default function HuntPredictionsPanel({huntId, huntTitle}:{huntId:number;huntTitle:string}) {
  const [data,setData]=useState<Data|null>(null);
  const [editKey,setEditKey]=useState("");
  const [editValue,setEditValue]=useState("");
  const [tab,setTab]=useDashboardTab<"balance"|"highest_x">("category", "balance", value=>value.replace("_","-"), value=>value==="highest-x"?"highest_x":"balance");
  useEffect(()=>{setEditKey("");},[tab]);
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const url=`/bonus-hunts/${huntId}/predictions`;
  const readGate = useRequestGate(huntId);
  async function refresh(silent=false, background=false){
    const read=readGate.begin(background);if(!read)return;
    try{const r=await api.get<Data>(url,{signal:read.signal,timeout:15000});if(read.isCurrent()){setData(r.data);if(!silent)setNotice("");}}
    catch(e){if(read.isCurrent()&&!silent)setNotice(message(e));}finally{read.finish();}
  }
  function message(e:unknown){const err=e as {response?:{data?:{detail?:string}}};const d:unknown=err.response?.data?.detail;return typeof d==="string"?d:"Request failed. Check your backend.";}
  useEffect(()=>{setData(null);setNotice("");setEditKey("");setEditValue("");void refresh();
    const update=async()=>{if(document.hidden)return;await refresh(true,true);};
    const timer=window.setInterval(()=>void update(),2000);
    const visible=()=>{if(!document.hidden)void update();};
    document.addEventListener("visibilitychange",visible);
    window.addEventListener("focus",visible);
    return()=>{window.clearInterval(timer);document.removeEventListener("visibilitychange",visible);window.removeEventListener("focus",visible);};
  },[huntId]);
  async function perform(action:()=>Promise<unknown>,success:string){setBusy(true);setNotice("");try{await action();await refresh(true);setNotice(success);}catch(e){setNotice(message(e));}finally{setBusy(false);}}
  const event=data?.event;
  const target = event?.status === "settled" ? (tab === "balance" ? event.final_balance : event.final_highest_x) : null;
  // Stored guesses historically used up to four decimal places. Integer units avoid float tie drift.
  const units = (v: string) => Math.round(Number(v) * 10000);
  const difference = (g: Guess) => target == null ? null : Math.abs(units(g.value) - units(target));
  const ranked = (data?.guesses ?? []).filter(g => g.category === tab);
  if (target != null) ranked.sort((a,b) => difference(a)! - difference(b)!);
  const isWinner = (g: Guess) => data?.winners?.[tab].some(w => w.discord_user_id === g.discord_user_id) ?? false;
  return <section className="content-card" aria-label="Discord Hunt Predictions">
    <div className="section-heading"><div><h3>{huntTitle} Predictions</h3></div><button className="nv-neutral-button" onClick={()=>void refresh()} disabled={busy}>Refresh</button></div>
    {notice&&<p className="b12-alert" role="status">{notice}</p>}
    {!event ? <div className="b12-create-fields">
      <button className="action-button" disabled={busy} onClick={()=>void perform(()=>api.post(url),"Publication queued. Check Discord and refresh for status.")}>Publish Discord prediction buttons</button>
    </div> : <>
      <div className="nv-prediction-stats"><div><small>Status</small><strong className="nv-prediction-status" data-status={event.status}>{event.status.toUpperCase()}</strong></div><div><small>Participants</small><strong><AnimatedValue value={new Set((data?.guesses??[]).map(g=>g.discord_user_id)).size}/></strong></div><div><small>Guesses</small><strong><AnimatedValue value={data?.guesses.length??0}/></strong></div></div>
      {event.last_error&&<p role="alert">Discord delivery error: {event.last_error}</p>}
      {(event.status==="open"||event.status==="publishing")&&<button className="secondary-button" disabled={busy} onClick={async ()=>{if(await uiConfirm("Close predictions? New submissions will be rejected."))void perform(()=>api.post(`${url}/close`),"Predictions closed.")}}>Close predictions</button>}
      {event.status==="closed"&&<p className="b12-note">Results are calculated automatically when the hunt is completed with every bonus opened. An incomplete hunt must be reopened and finished before results can be calculated.</p>}
      {event.status==="settled"&&<div className="b12-metrics"><div><small>Final balance</small><strong>{formatPrediction(event.final_balance)}</strong></div><div><small>Highest X</small><strong>{formatPrediction(event.final_highest_x)}x</strong></div></div>}
      {data?.winners&&<div className="kcms-prediction-winners" aria-label="Prediction winners">{(["balance","highest_x"] as const).map(category=><section className="content-card kcms-prediction-winner" key={category}>
        <h4>🏆 {category==="balance"?"Balance Winner":"Highest X Winner"}{data.winners![category].length>1?"s":""}</h4>
        <small>Actual result: {formatPrediction(category==="balance"?event.final_balance:event.final_highest_x)}{category==="highest_x"?"x":""}</small>
        {data.winners![category].length?data.winners![category].map(w=><div className="kcms-prediction-winner-person" key={w.discord_user_id}>
          <small>Kick username</small><strong>{w.display_name||data.guesses.find(g=>g.discord_user_id===w.discord_user_id)?.display_name||"Registered member"}</strong>
          <small>Rainbet username</small><strong>{w.rainbet_username||"Not available"}</strong>
          <div className="kcms-winner-numbers"><div><small>Winning guess</small><strong>{formatPrediction(w.guess)}{category==="highest_x"?"x":""}</strong></div><div><small>Difference</small><strong>{formatPrediction(w.difference)}{category==="highest_x"?"x":""}</strong></div></div>
        </div>):<p>No valid guesses</p>}
      </section>)}</div>}
      <div className="content-card" style={{marginTop:12}}><div className="section-heading"><h4>Submitted guesses</h4></div>
        <div className="kcms-prediction-tabs" role="tablist" aria-label="Prediction category"><button role="tab" aria-selected={tab==="balance"} className={tab==="balance"?"action-button":"secondary-button"} onClick={()=>{setTab("balance");setEditKey("")}}>Balance ({(data?.guesses??[]).filter(g=>g.category==="balance").length})</button><button role="tab" aria-selected={tab==="highest_x"} className={tab==="highest_x"?"action-button":"secondary-button"} onClick={()=>{setTab("highest_x");setEditKey("")}}>Highest X ({(data?.guesses??[]).filter(g=>g.category==="highest_x").length})</button></div>
        <div className="table-wrapper"><ResponsiveTable className="streamer-table nv-guess-table" style={{width:"100%"}}><colgroup><col className="nv-guess-index"/><col className="nv-guess-member"/><col className="nv-guess-value"/><col className="nv-guess-action"/></colgroup><thead><tr><th>#</th><th>Member</th><th>Guess</th>{target != null ? <th>Difference ↑</th> : <th>Action</th>}</tr></thead><tbody>
          {ranked.map((g,i)=>{const key=`${g.discord_user_id}:${g.category}`;return <tr key={`${key}:${i}`}><td>{i+1}</td><td>{isWinner(g) && <strong>🏆 </strong>}{g.display_name || "Registered member"}</td><td>{target==null&&event.status!=="settled"&&editKey===key?<div className="nv-guess-input"><input aria-label="Correct guess" type="number" min="0" step="0.01" value={editValue} onChange={e=>setEditValue(e.target.value)} /></div>:<span>{formatPrediction(g.value)}{tab==="highest_x"?"x":""}</span>}</td><td>{target != null ? formatPrediction(difference(g)!/10000) : event.status!=="settled"&&<>{editKey===key?<span className="nv-guess-editor"><button className="action-button" disabled={busy||!number2.test(editValue)} onClick={()=>void perform(async()=>{await api.patch(`${url}/guesses/${g.discord_user_id}/${g.category}`,{value:editValue});setEditKey("");},"Guess corrected and audited")}>Save</button><button className="nv-neutral-button" onClick={()=>setEditKey("")}>Cancel</button></span>:<button className="nv-neutral-button" disabled={busy} onClick={()=>{setEditKey(key);setEditValue(formatPrediction(g.value));}}>Edit</button>}</>}</td></tr>})}
        </tbody></ResponsiveTable></div>
      </div>

    </>}
    <p className="b12-note">New prediction results use the total recorded payouts, excluding starting balance. Previously settled results are preserved.</p>
  </section>;
}
