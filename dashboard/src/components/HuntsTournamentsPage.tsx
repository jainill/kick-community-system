import { useEffect, useState } from "react";
import { api } from "../services/api";

type Bonus = {id:string; slot:string; cost:number; bet:number; payout:number|null};
type Hunt = {id:number;title:string;status:string;starting_balance:number;total_cost:number;total_payout:number;profit:number;total_bonuses:number;opened_bonuses:number;entries:Bonus[];overlay_token:string};
type Player = {id:number;kick_username:string;placement:number|null;score:number|null};
type Match = {id:string;a:number;b:number|null;winner:number|null;score_a:number|null;score_b:number|null};
type Tournament = {id:number;title:string;status:string;max_participants:number;participants:Player[];rounds:{number:number;matches:Match[]}[];champion_id:number|null;overlay_token:string};
function problem(err:unknown): string { const x=err as {response?:{data?:{detail?:string}}};return x?.response?.data?.detail || "Request failed. See backend logs."; }

export default function HuntsTournamentsPage({kind}:{kind:"hunts"|"tournaments"}) {
  const [hunts,setHunts]=useState<Hunt[]>([]); const [tourneys,setTourneys]=useState<Tournament[]>([]);
  const [activeId,setActiveId]=useState<number|null>(null); const [title,setTitle]=useState("");
  const [balance,setBalance]=useState("0"); const [maxPlayers,setMaxPlayers]=useState("16");
  const [slot,setSlot]=useState("");const [cost,setCost]=useState("");const [bet,setBet]=useState("");
  const [name,setName]=useState("");const [message,setMessage]=useState("");const [busy,setBusy]=useState(false);
  const base=kind==="hunts"?"/bonus-hunts":"/tournaments";
  async function refresh(silent=false){try{const {data}=await api.get(base);if(kind==="hunts")setHunts(data.hunts||[]);else setTourneys(data.tournaments||[]);if(!silent)setMessage("");}catch(e){if(!silent)setMessage(problem(e));}}
  useEffect(()=>{setActiveId(null);void refresh();const tick=window.setInterval(()=>{if(!document.hidden)void refresh(true);},2000);return()=>window.clearInterval(tick);},[kind]);
  const collection=kind==="hunts"?hunts:tourneys;const selected=collection.find(x=>x.id===activeId) || collection[0];
  const hunt=kind==="hunts"?selected as Hunt|undefined:undefined; const tournament=kind==="tournaments"?selected as Tournament|undefined:undefined;
  async function perform(request:()=>Promise<unknown>){setBusy(true);setMessage("");try{await request();await refresh(true);setMessage("Saved successfully.");}catch(e){setMessage(problem(e));}finally{setBusy(false);}}
  function overlayUrl(type:"hunt"|"tournament",token:string){return `${window.location.origin}/?overlay=${type}&token=${encodeURIComponent(token)}`;}
  async function copyOverlay(type:"hunt"|"tournament",token:string){await navigator.clipboard.writeText(overlayUrl(type,token));setMessage("OBS browser-source URL copied. Keep this link private.");}
  return <div className="b7-page">
    <div className="content-card"><div className="section-heading"><div><h3>{kind==="hunts"?"Bonus Hunt Control":"Tournament Control"}</h3><p>Live controls, 2-second refresh and an OBS browser source.</p></div></div>
      <div className="b7-inline"><input placeholder={kind==="hunts"?"New hunt title":"New tournament title"} maxLength={150} value={title} onChange={e=>setTitle(e.target.value)} />
        {kind==="hunts"?<input aria-label="Starting balance" type="number" min="0" placeholder="Starting balance" value={balance} onChange={e=>setBalance(e.target.value)}/>:<input aria-label="Maximum players" type="number" min="2" max="128" value={maxPlayers} onChange={e=>setMaxPlayers(e.target.value)}/>}
        <button className="action-button" disabled={busy || !title.trim()} onClick={()=>perform(async()=>{const r=await api.post(base,kind==="hunts"?{title,starting_balance:Number(balance)}:{title,max_participants:Number(maxPlayers)});setActiveId(r.data.id);setTitle("");})}>Create</button></div>
      <div className="b7-inline"><label>Choose active {kind==="hunts"?"hunt":"tournament"}<select value={selected?.id??""} onChange={e=>setActiveId(Number(e.target.value))}>{collection.map(x=><option key={x.id} value={x.id}>{x.title} ({x.status})</option>)}</select></label>
      <button className="secondary-button" onClick={()=>void refresh()} disabled={busy}>Refresh</button></div>{message&&<p role="status">{message}</p>}
    </div>
    {hunt && <><div className="b7-stats">{[["Bonuses",`${hunt.opened_bonuses} / ${hunt.total_bonuses}`],["Total cost",hunt.total_cost],["Total payout",hunt.total_payout],["Net result",hunt.profit]].map(([label,value])=><div className="content-card" key={String(label)}><small>{label}</small><strong>{value}</strong></div>)}</div>
      <div className="content-card"><div className="section-heading"><h3>{hunt.title}</h3><span className="status active-status">{hunt.status}</span></div>
        <div className="b7-inline"><button className="secondary-button" disabled={busy} onClick={()=>perform(()=>api.patch(`/bonus-hunts/${hunt.id}/status`,{status:hunt.status==="active"?"completed":"active"}))}>{hunt.status==="active"?"Complete Hunt":"Start / Reopen Hunt"}</button>
        <button className="secondary-button" onClick={()=>void copyOverlay("hunt",hunt.overlay_token)}>Copy OBS Overlay URL</button></div>
        <h3>Add bonus</h3><div className="b7-inline"><input placeholder="Slot title" value={slot} onChange={e=>setSlot(e.target.value)}/><input type="number" min="0" placeholder="Cost" value={cost} onChange={e=>setCost(e.target.value)}/><input type="number" min="0" placeholder="Bet" value={bet} onChange={e=>setBet(e.target.value)}/><button className="action-button" disabled={busy||!slot.trim()||hunt.status==="completed"} onClick={()=>perform(async()=>{await api.post(`/bonus-hunts/${hunt.id}/bonuses`,{slot,cost:Number(cost||0),bet:Number(bet||0)});setSlot("");setCost("");setBet("");})}>Add</button></div>
        <div className="table-wrapper"><table className="streamer-table"><thead><tr><th>Slot</th><th>Cost</th><th>Bet</th><th>Payout</th><th>Actions</th></tr></thead><tbody>{hunt.entries.map(entry=><tr key={entry.id}><td>{entry.slot}</td><td>{entry.cost}</td><td>{entry.bet}</td><td>{entry.payout??"Waiting"}</td><td><button className="secondary-button" disabled={busy||hunt.status==="completed"} onClick={()=>{const payout=window.prompt(`Payout for ${entry.slot}`,String(entry.payout??0));if(payout!==null&&payout.trim()!==""&&Number.isSafeInteger(Number(payout))&&Number(payout)>=0)void perform(()=>api.post(`/bonus-hunts/${hunt.id}/bonuses/${entry.id}/open`,{payout:Number(payout)}));}}>Set Payout</button> <button className="danger-button" disabled={busy||hunt.status==="completed"} onClick={()=>{if(window.confirm("Remove this bonus?"))void perform(()=>api.delete(`/bonus-hunts/${hunt.id}/bonuses/${entry.id}`));}}>Remove</button></td></tr>)}</tbody></table></div>
      </div></>}
    {tournament && <><div className="content-card"><div className="section-heading"><h3>{tournament.title}</h3><span className="status active-status">{tournament.status}</span></div>
      <div className="b7-inline"><button className="secondary-button" onClick={()=>void copyOverlay("tournament",tournament.overlay_token)}>Copy OBS Overlay URL</button>{tournament.status==="draft"&&<button disabled={busy||tournament.participants.length<2} className="action-button" onClick={()=>perform(()=>api.post(`/tournaments/${tournament.id}/start`))}>Start Tournament</button>}</div>
      {tournament.status==="draft"&&<div className="b7-inline"><input placeholder="Kick participant username" value={name} onChange={e=>setName(e.target.value)}/><button className="action-button" disabled={busy||!name.trim()} onClick={()=>perform(async()=>{await api.post(`/tournaments/${tournament.id}/participants`,{kick_username:name});setName("");})}>Add Player</button></div>}
      <h3>Participants ({tournament.participants.length}/{tournament.max_participants})</h3><div className="b7-players">{tournament.participants.map(p=><div key={p.id} className="b7-player">{p.kick_username} {tournament.status==="draft"&&<button className="secondary-button" disabled={busy} onClick={()=>perform(()=>api.delete(`/tournaments/${tournament.id}/participants/${p.id}`))}>Remove</button>}</div>)}</div></div>
      {tournament.rounds.map(r=><div className="content-card" key={r.number}><h3>Round {r.number}</h3><div className="b7-matches">{r.matches.map(m=>{const a=tournament.participants.find(x=>x.id===m.a)?.kick_username||"Unknown";const b=tournament.participants.find(x=>x.id===m.b)?.kick_username||"Bye";return <div className="b7-match" key={m.id}><strong>{a} vs {b}</strong><small>{m.winner?`Winner: ${tournament.participants.find(x=>x.id===m.winner)?.kick_username}`:"Awaiting score"}</small>{m.winner===null&&tournament.status==="active"&&<button className="action-button" disabled={busy} onClick={()=>{const choice=window.prompt(`Winner ID: ${a}=${m.a}, ${b}=${m.b}`);if(!choice)return;const winner_id=Number(choice);if(winner_id!==m.a&&winner_id!==m.b){setMessage("Choose one of the player IDs shown.");return;}const rawA=window.prompt(`Score for ${a}`,"0");if(rawA===null)return;const rawB=window.prompt(`Score for ${b}`,"0");if(rawB===null)return;void perform(()=>api.post(`/tournaments/${tournament.id}/matches/${m.id}/result`,{winner_id,score_a:Number(rawA),score_b:Number(rawB)}));}}>Record Result</button>}</div>;})}</div></div>)}
      {tournament.champion_id&&<div className="content-card"><h3>Champion: {tournament.participants.find(p=>p.id===tournament.champion_id)?.kick_username}</h3></div>}
      </>}
  </div>;
}

export function StreamOverlay(){
  const params=new URLSearchParams(window.location.search);const type=params.get("overlay");const token=params.get("token")||"";
  const [data,setData]=useState<any>(null);
  useEffect(()=>{let active=true;const get=()=>void api.get(type==="hunt"?`/bonus-hunts/overlay/${encodeURIComponent(token)}`:`/tournaments/overlay/${encodeURIComponent(token)}`).then(r=>{if(active)setData(r.data);}).catch(()=>{});get();const timer=window.setInterval(get,2000);return()=>{active=false;clearInterval(timer);};},[type,token]);
  return <main className="b7-overlay"><h1>{data?.title||"KCMS Live Overlay"}</h1>{data&& (type==="hunt"?<><div className="b7-overlay-stats"><span>Bonuses {data.opened_bonuses}/{data.total_bonuses}</span><span>Cost {data.total_cost}</span><span>Win {data.total_payout}</span><span>Net {data.profit}</span></div><div>{data.entries.slice(-8).map((x:Bonus)=><div className="b7-overlay-row" key={x.id}>{x.slot}<strong>{x.payout??"Pending"}</strong></div>)}</div></>:<>{data.rounds.map((r:{number:number;matches:Match[]})=><section key={r.number}><h2>Round {r.number}</h2>{r.matches.map(m=><div className="b7-overlay-row" key={m.id}>{data.participants.find((p:Player)=>p.id===m.a)?.kick_username} vs {data.participants.find((p:Player)=>p.id===m.b)?.kick_username||"Bye"}<strong>{data.participants.find((p:Player)=>p.id===m.winner)?.kick_username||"Pending"}</strong></div>)}</section>)}</> )}</main>;
}
