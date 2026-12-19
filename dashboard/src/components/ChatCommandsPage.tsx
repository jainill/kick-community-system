import { useDashboardTab } from "../services/useDashboardRoute";
import { ThemedSelect } from "./UiControls";
import AnimatedValue from "./AnimatedValue";
import MessagePreview from "./MessagePreview";
import { uiConfirm } from "./UiDialog";
import { useEffect, useState } from "react";
import { commandCategory, commandIntervalSeconds, commandsForTab } from "../services/commandLists";
import BuiltinCommandsPanel from "./BuiltinCommandsPanel";
import { getCustomChatCommands, saveCustomChatCommand, deleteCustomChatCommand,
  type CustomChatCommand, type CustomChatCommandInput } from "../services/api";

function errorText(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail;
  return typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map(x => String(x?.msg || "Invalid input")).join("; ") : fallback;
}
const blank: CustomChatCommandInput = {name:"!hello", aliases:[],response:"Hello {username}!",description:"",
  permission:"viewer",cooldown_seconds:5,enabled:true,timer_minutes:0};
export default function ChatCommandsPage() {
  const [items,setItems]=useState<CustomChatCommand[]>([]);
  const [tab,setTab]=useDashboardTab<"builtins"|"custom"|"timers">("commands", "builtins");
  const [builtinRefresh,setBuiltinRefresh]=useState(0);
  const [query,setQuery]=useState("");
  const [status,setStatus]=useState("all");
  useEffect(()=>{setQuery("");setStatus("all");},[tab]);
  const [form,setForm]=useState<CustomChatCommandInput>({...blank});
  const [editing,setEditing]=useState<number|null>(null);
  const [aliasText,setAliasText]=useState("");
  const [error,setError]=useState("");
  const [timerValue,setTimerValue]=useState("0");
  const [timerUnit,setTimerUnit]=useState("minutes");
  const [busy,setBusy]=useState(false);
  async function refresh(){try {const r=await getCustomChatCommands();setItems(r.commands);} catch(e:any){setError(errorText(e,"Couldn't load chat commands."));}}
  useEffect(()=>{void refresh();},[]);
  function edit(c:CustomChatCommand){setEditing(c.id);setAliasText(c.aliases.join(", "));
    const seconds=commandIntervalSeconds(c);
    setTimerUnit(seconds%60===0?"minutes":"seconds");setTimerValue(String(seconds%60===0?seconds/60:seconds));
    setForm({name:c.name,aliases:c.aliases,response:c.response,description:c.description,permission:c.permission,
      cooldown_seconds:c.cooldown_seconds,enabled:c.enabled,timer_minutes:c.timer_minutes});}
  function reset(){setEditing(null);setAliasText("");setForm({...blank});setTimerValue("0");setTimerUnit("minutes");}
  async function save(){setError("");const seconds=Number(timerValue)*(timerUnit==="seconds"?1:timerUnit==="hours"?3600:60);
    if (!/^\d+$/.test(timerValue)||!Number.isSafeInteger(seconds)||seconds<0||seconds>86400||(seconds>0&&seconds<30)){setError("Use a whole number: 0 disables the timer, otherwise 30 seconds to 24 hours.");return;}
    if(tab==="timers" && editing===null && seconds===0){setError("A new timer needs an interval of at least 30 seconds.");return;}
    if(!Number.isInteger(form.cooldown_seconds)||form.cooldown_seconds<0||form.cooldown_seconds>3600){setError("Cooldown must be a whole number from 0 to 3600 seconds.");return;}
    setBusy(true);try{await saveCustomChatCommand({...form,timer_minutes:Math.floor(seconds/60),timer_seconds:seconds,
    aliases:aliasText.split(",").map(s=>s.trim()).filter(Boolean)},editing??undefined);reset();setTab(commandCategory({timer_seconds:seconds,timer_minutes:0}));await refresh();}
    catch(e:any){setError(errorText(e,"Failed to save command."));}finally{setBusy(false);}}
  async function remove(id:number){if(!await uiConfirm("Delete this command?"))return;setBusy(true);
    try{await deleteCustomChatCommand(id);await refresh();if(editing===id)reset();}
    catch(e:any){setError(errorText(e,"Failed to delete command."));}finally{setBusy(false);}}
  const savedCommand = items.find(c => c.id === editing);
  const categoryItems = commandsForTab(items, tab);
  const active = categoryItems.filter(item => item.enabled).length;
  const timed = categoryItems.filter(item => item.enabled && commandIntervalSeconds(item) > 0).length;
  const visible = categoryItems.filter(c => [c.name,c.description,c.response,...c.aliases].join(" ").toLowerCase().includes(query.trim().toLowerCase())
    && (status==="all"||(status==="enabled"?c.enabled:!c.enabled)));
  return <div className="kcms-command-studio">
    <div className="kcms-studio-heading kcms-command-heading"><div><span className="kcms-mini-label">KICK AUTOMATION</span><h2>Commands &amp; Timers</h2><p>Set up chat replies, permissions, cooldowns and scheduled announcements.</p></div>
      <button className="nv-neutral-button" onClick={() => {void refresh();setBuiltinRefresh(v=>v+1);}}>Refresh</button></div>
    <div className="kcms-command-tabs" aria-label="Command categories">
      {([ ["builtins","Built-in Commands"], ["custom","Custom Commands"], ["timers","Timers"] ] as const).map(([id,label])=><button key={id} type="button" className="secondary-button" aria-pressed={tab===id} onClick={()=>{setTab(id);setQuery("");setStatus("all");}}>{label}</button>)}
    </div>
    {tab==="builtins"?<BuiltinCommandsPanel refreshKey={builtinRefresh}/>:<>
    <div className="kcms-command-stats">
      <div><strong><AnimatedValue value={categoryItems.length}/></strong><span>Configured</span></div>
      <div><strong><AnimatedValue value={active}/></strong><span>Enabled</span></div>
      <div><strong><AnimatedValue value={timed}/></strong><span>Scheduled</span></div>
    </div>
    {error&&<p className="error-message" role="alert">{error}</p>}
    {tab==="timers"&&<p className="kcms-command-hint">Timers have a positive interval. They remain callable chat commands; set the interval to zero to move a saved timer to Custom Commands.</p>}
    <div className="kcms-command-workspace">
      <section className="content-card kcms-command-editor"><div className="section-heading"><div><span className="kcms-mini-label">COMMAND EDITOR</span><h3>{editing?`Edit ${form.name}`:tab==="timers"?"Create a timer":"Create a command"}</h3></div></div>
        <div className="form-grid">
          <label>Command<input value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder="!hello"/></label>
          <label>Aliases (comma-separated)<input value={aliasText} onChange={e=>setAliasText(e.target.value)} placeholder="!hi, !hey"/></label>
          <label>Who can use it?<ThemedSelect value={form.permission} onChange={e=>setForm({...form,permission:e.target.value as CustomChatCommandInput["permission"]})}><option value="viewer">Everyone</option><option value="moderator">Moderator or streamer</option><option value="broadcaster">Streamer only</option></ThemedSelect></label>
          <label>Cooldown (seconds)<input type="number" min="0" max="3600" value={form.cooldown_seconds} onChange={e=>setForm({...form,cooldown_seconds:Number(e.target.value)})}/></label>
          <label>Timer interval (0 = disabled)<input type="number" min="0" step="1" value={timerValue} onChange={e=>setTimerValue(e.target.value)}/></label><label>Interval unit<ThemedSelect value={timerUnit} onChange={e=>setTimerUnit(e.target.value)}><option value="seconds">Seconds</option><option value="minutes">Minutes</option><option value="hours">Hours</option></ThemedSelect></label>
          <label>Description<input value={form.description} onChange={e=>setForm({...form,description:e.target.value})} placeholder="What does this command do?"/></label>
        </div>
        {savedCommand && <div className="kcms-command-preview" aria-label="Currently active message">
          <strong>Currently active message</strong>
          <p>{savedCommand.enabled ? "Enabled (saved)" : "Disabled (saved): no reply or timer delivery"}</p>
          <small>Saved chat reply template</small>
          <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{savedCommand.response || "No message configured."}</p>
          <small>Saved scheduled announcement</small>
          <p>{(savedCommand.timer_seconds ?? savedCommand.timer_minutes*60) > 0 ? `Every ${savedCommand.timer_seconds ?? savedCommand.timer_minutes*60} seconds when enabled` : "Timer off"}</p>
          {(savedCommand.timer_seconds ?? savedCommand.timer_minutes*60) > 0 && <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{savedCommand.response.replace(/\{(?:username|points|args|command)\}/g, "").trim() || "No announcement text to send."}</p>}
          <small>Scheduled announcements remove viewer-specific variables. Unsaved edits do not change saved messages.</small>
        </div>}
        <label className="kcms-command-reply">Reply message<textarea rows={4} value={form.response} onChange={e=>setForm({...form,response:e.target.value})} placeholder="Hello {username}!"/></label>
        <p className="kcms-command-hint">Variables: <code>{'{username}'}</code> <code>{'{points}'}</code> <code>{'{command}'}</code> <code>{'{args}'}</code>. Scheduled messages must be fixed text.</p>
        <MessagePreview message={form.response} label="Chat reply preview"/>
        {Number(timerValue)>0&&<MessagePreview message={form.response.replace(/\{(?:username|points|args|command)\}/g, "").trim()} label="Scheduled announcement preview"/>}
        <label className="kcms-command-toggle"><input type="checkbox" role="switch" checked={form.enabled} onChange={e=>setForm({...form,enabled:e.target.checked})}/> Command enabled</label>
        <div className="table-actions"><button className="action-button" disabled={busy} onClick={()=>void save()}>{busy?"Saving...":editing?"Save Changes":tab==="timers"?"Create Timer":"Create Command"}</button>{editing&&<button className="nv-neutral-button" onClick={reset}>Cancel edit</button>}</div>
      </section>
      <section className="content-card kcms-command-library"><div className="section-heading"><div><span className="kcms-mini-label">AUTOMATION LIBRARY</span><h3>{tab==="timers"?"Scheduled commands":"Your commands"} (<AnimatedValue value={visible.length}/>)</h3></div></div>
        <div className="kcms-command-filters"><label>Search<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Command, alias or message"/></label><label>Status<ThemedSelect value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All</option><option value="enabled">Enabled</option><option value="disabled">Disabled</option></ThemedSelect></label></div>
        <div className="kcms-command-list">{visible.map(c=><article className="kcms-command-card" key={c.id}>
          <div className="kcms-command-card-head"><strong>{c.name}</strong><span className={c.enabled?"kcms-pill-on":"kcms-pill-off"}>{c.enabled?"Enabled":"Off"}</span></div>
          {c.aliases.length>0&&<small>Aliases: {c.aliases.join(", ")}</small>}
          <p>{c.response}</p><div className="kcms-command-meta"><span>{c.permission}</span><span>Cooldown: {c.cooldown_seconds}s</span><span>{(commandIntervalSeconds(c))?`Every ${commandIntervalSeconds(c)}s`:"Timer off"}</span></div>
          <div className="table-actions"><button className="nv-neutral-button" onClick={()=>edit(c)}>Edit</button><button className="danger-button" disabled={busy} onClick={()=>void remove(c.id)}>Delete</button></div>
        </article>)}</div>
        {!visible.length&&<p>{categoryItems.length?"No matching commands.":tab==="timers"?"No timers yet. Create your first one using the editor.":"No custom commands yet. Create your first one using the editor."}</p>}
      </section>
    </div>
    </>}
  </div>;
}
