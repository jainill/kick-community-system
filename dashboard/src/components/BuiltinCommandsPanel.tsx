import { ThemedSelect } from "./UiControls";
import AnimatedValue from "./AnimatedValue";
import { useEffect, useState } from "react";
import { api } from "../services/api";

type BuiltinConfig = {
  name: string; aliases: string[]; response: string; enabled: boolean;
  permission: "viewer" | "registered" | "moderator" | "broadcaster";
  cooldown_seconds: number;
};
type BuiltinCommand = BuiltinConfig & {
  key: string; description: string; variables: string[]; default: BuiltinConfig; editable: boolean; shop_url?: string | null;
};
function errorText(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail;
  return typeof detail === "string" ? detail : Array.isArray(detail)
    ? detail.map(x => String(x?.msg || "Invalid input")).join("; ") : fallback;
}
const previewFields: Record<string, string> = {
  username: "Viewer_01", points: "1250", rank: "3", args: "Example",
  leaderboard: "1 Viewer_02 2400  2 Viewer_03 1500  3 Viewer_01 1250",
  items: "Example reward: 100 points", response: "Original command result",
};
const sampleReplies: Record<string, string> = {
  signup: "Your Kick account is registered with this community!",
  points: "@Viewer_01, you have 1250 points.",
  rank: "@Viewer_01, your rank is #3 with 1250 points.",
  top: "Top members  " + previewFields.leaderboard,
  shop: "Community shop: " + previewFields.items,
  buy: "@Viewer_01, purchase successful: Example reward for 100 points. Your reward is pending.",
  slot: "Example slot request accepted.",
};
function copyConfig(c: BuiltinConfig): BuiltinConfig {
  return {name:c.name, aliases:[...c.aliases], response:c.response, enabled:c.enabled,
    permission:c.permission, cooldown_seconds:c.cooldown_seconds};
}

export default function BuiltinCommandsPanel({refreshKey}: {refreshKey: number}) {
  const [commands,setCommands]=useState<BuiltinCommand[]>([]);
  const [selected,setSelected]=useState<BuiltinCommand|null>(null);
  const [form,setForm]=useState<BuiltinConfig|null>(null);
  const [aliasText,setAliasText]=useState("");
  const [query,setQuery]=useState("");
  const [status,setStatus]=useState("all");
  const [error,setError]=useState("");
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const [loading,setLoading]=useState(true);
  function select(c:BuiltinCommand){setSelected(c);setForm(copyConfig(c));setAliasText(c.aliases.join(", "));setError("");setNotice("");}
  useEffect(()=>{
    let active=true;
    setLoading(true);setError("");
    api.get<{commands:BuiltinCommand[]}>("/dashboard/chat-commands/built-ins").then(({data})=>{
      if(!active)return;
      setCommands(data.commands);
      const next=data.commands.find(c=>c.key===selected?.key) || data.commands.find(c=>c.key==="points") || data.commands[0];
      if(next)select(next);
    }).catch(e=>{if(active)setError(errorText(e,"Couldn't load built-in commands."));})
      .finally(()=>{if(active)setLoading(false);});
    return ()=>{active=false;};
  },[refreshKey]);
  async function save(){
    if(!selected||!form||!selected.editable)return;
    setError("");setNotice("");
    if(!form.name.trim()){setError("Enter a command name.");return;}
    if(!Number.isInteger(form.cooldown_seconds)||form.cooldown_seconds<0||form.cooldown_seconds>3600){setError("Cooldown must be a whole number from 0 to 3600 seconds.");return;}
    const aliases=aliasText.split(",").map(s=>s.trim()).filter(Boolean);
    if(aliases.length>8){setError("Use at most eight aliases.");return;}
    setBusy(true);
    try{
      const {data}=await api.put<{command:BuiltinCommand}>(`/dashboard/chat-commands/built-ins/${selected.key}`,{...form,aliases});
      setCommands(old=>old.map(c=>c.key===data.command.key?data.command:c));
      select(data.command);setNotice("Command settings saved.");
    }catch(e:any){setError(errorText(e,"Unable to save command settings."));}finally{setBusy(false);}
  }
  function restore(){if(!selected?.editable)return;setForm(copyConfig(selected.default));setAliasText(selected.default.aliases.join(", "));setError("");setNotice("Default values loaded. Save to apply them.");}
  const visible=commands.filter(c=>[c.name,c.description,...c.aliases].join(" ").toLowerCase().includes(query.trim().toLowerCase())&&(status==="all"||(status==="enabled"?c.enabled:!c.enabled)));
  function exampleReply(c:BuiltinCommand, f:BuiltinConfig):string {
    const base=sampleReplies[c.key]||previewFields.response;
    const url=c.key==="shop" ? c.shop_url : null;
    if(url && (!f.response.trim() || f.response.trim()==="{shop_url}"))return url;
    const fits=(v:string)=>Array.from(v).length<=500 && new TextEncoder().encode(v).length<=2048;
    let result=f.response.trim()?f.response.replace(/\{([^{}]+)\}/g,(token,key:string)=>key==="command"?f.name:key==="response"?base:key==="shop_url"&&url?url:(previewFields[key]??token)):base;
    if(c.key==="shop" && !url && f.response.includes("{shop_url}"))result=base;
    if(c.key==="shop" && url && !result.includes(url))result=fits(result+" | "+url)?result+" | "+url:url;
    if(c.key==="shop" && !fits(result))result=url||"The community shop listing is too long. Ask a moderator for available rewards.";
    return result;
  }
  const example=selected&&form?exampleReply(selected,form):"";
  return <div className="kcms-builtin-panel">
    <div className="kcms-command-stats"><div><strong><AnimatedValue value={commands.length}/></strong><span>Built-in commands</span></div><div><strong><AnimatedValue value={commands.filter(c=>c.enabled).length}/></strong><span>Enabled</span></div><div><strong><AnimatedValue value={commands.filter(c=>!c.enabled).length}/></strong><span>Disabled</span></div></div>
    {error&&<p className="error-message" role="alert">{error}</p>}
    {notice&&<p className="kcms-command-notice" role="status">{notice}</p>}
    {loading&&<p>Loading built-in command settings…</p>}
    <div className="kcms-command-workspace">
      <section className="content-card kcms-command-editor">
        <div className="section-heading"><div><span className="kcms-mini-label">COMMAND CONFIGURATION</span><h3>{selected?selected.description:"Select a command"}</h3></div></div>
        {selected&&form&&<fieldset className="kcms-builtin-fields" disabled={!selected.editable||busy||loading}>
          {!selected.editable&&<p className="kcms-command-hint">You have read-only access to these settings.</p>}
          <div className="form-grid">
            <label>Command name<input value={form.name} maxLength={50} onChange={e=>setForm({...form,name:e.target.value})}/></label>
            <label>Aliases (comma-separated)<input value={aliasText} onChange={e=>setAliasText(e.target.value)} placeholder="!balance, !coins"/></label>
            <label>Who can use it?<ThemedSelect value={form.permission} onChange={e=>setForm({...form,permission:e.target.value as BuiltinConfig["permission"]})}><option value="viewer">Everyone (existing eligibility rules)</option><option value="registered">Approved registered members</option><option value="moderator">Moderator or streamer</option><option value="broadcaster">Streamer only</option></ThemedSelect></label>
            <label>Chat cooldown (seconds)<input type="number" min="0" max="3600" step="1" value={form.cooldown_seconds} onChange={e=>setForm({...form,cooldown_seconds:Number(e.target.value)})}/></label>
          </div>
          <div className="kcms-command-preview" aria-label="Currently active response">
            <strong>Currently active response</strong>
            <p>{selected.enabled ? "Enabled (saved)" : "Disabled (saved): no command reply"}</p>
            <small>{selected.response.trim() ? "Saved custom template" : "Original default (depends on command outcome)"}</small>
            {selected.response.trim() ? <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{selected.response}</p> : <p>Example: {exampleReply(selected,selected)}</p>}
            {selected.key==="shop"&&selected.response.trim()&&<p style={{overflowWrap:"anywhere"}}>Example: {exampleReply(selected,selected)}</p>}
            <small>Variables and command outcomes are resolved when invoked. Unsaved edits appear only in the editor and example preview.</small>
          </div>
          <label className="kcms-command-reply">Custom reply (blank = original default)<textarea rows={5} maxLength={500} value={form.response} onChange={e=>setForm({...form,response:e.target.value})} placeholder={selected.key==="shop"&&selected.shop_url?"{shop_url}":sampleReplies[selected.key]||"Original command reply"}/></label>
          <div className="kcms-command-hint">Available variables<div className="kcms-command-variables">{selected.variables.map(variable=><button key={variable} type="button" className="secondary-button" onClick={()=>setForm({...form,response:(form.response+(form.response?" ":"")+"{"+variable+"}").slice(0,500)})}>{"{"+variable+"}"}</button>)}</div></div>
          <p className="kcms-command-hint">{selected.key==="rank"?"Include {rank} and {points}, or {response}.":["points","top","shop"].includes(selected.key)?`Include {${selected.key==="top"?"leaderboard":selected.key==="shop"?"shop_url":"points"}} or {response}.`:"Include {response} to preserve the original outcome, including errors."} Invalid or unavailable values never replace the original outcome.</p>
          {selected.key==="shop"&&<p className="kcms-command-hint">Use {"{shop_url}"} alone for the most reliable delivery. Kick rejected text combined with the URL in our live test. {selected.shop_url?"The URL follows the configured public origin.":"Public shop URL is not configured; the original item listing is used."}</p>}
          {selected.key==="slot"&&<p className="kcms-command-hint">The primary trigger and enabled status are shared with Slot Queue. Its existing slot-request cooldown and Discord notification settings are unchanged.</p>}
          {selected.key==="buy"&&<p className="kcms-command-hint">This controls the general purchase command. Individual shop-item purchase commands remain separate.</p>}
          <label className="kcms-command-toggle"><input type="checkbox" role="switch" checked={form.enabled} onChange={e=>setForm({...form,enabled:e.target.checked})}/> Command enabled</label>
          <div className="kcms-command-preview"><span className="kcms-mini-label">KICK CHAT PREVIEW · EXAMPLE DATA</span>{form.enabled?<><p><strong>Viewer_01:</strong> {form.name}{selected.key==="buy"?" Example reward":selected.key==="slot"?" Example slot":""}</p><p><strong>StreamVolt Bot:</strong> {example}</p></>:<p>Command disabled. No command response.</p>}</div>
          <div className="table-actions kcms-command-form-actions"><button className="nv-neutral-button" type="button" onClick={restore}>Restore Default</button><button className="action-button" type="button" onClick={()=>void save()}>{busy?"Saving…":"Save Changes"}</button></div>
        </fieldset>}
      </section>
      <section className="content-card kcms-command-library">
        <div className="section-heading"><div><span className="kcms-mini-label">BUILT-IN LIBRARY</span><h3>Commands (<AnimatedValue value={visible.length}/>)</h3></div></div>
        <div className="kcms-command-filters"><label>Search<input value={query} onChange={e=>setQuery(e.target.value)} placeholder="Command or alias"/></label><label>Status<ThemedSelect value={status} onChange={e=>setStatus(e.target.value)}><option value="all">All</option><option value="enabled">Enabled</option><option value="disabled">Disabled</option></ThemedSelect></label></div>
        <div className="kcms-command-list">{visible.map(c=><article key={c.key} className={"kcms-command-card"+(selected?.key===c.key?" kcms-command-card-selected":"")}>
          <div className="kcms-command-card-head"><strong>{c.name}</strong><span className={c.enabled?"kcms-pill-on":"kcms-pill-off"}>{c.enabled?"Enabled":"Off"}</span></div>
          <p>{c.description}</p>{c.aliases.length>0&&<small>Aliases: {c.aliases.join(", ")}</small>}
          <div className="kcms-command-meta"><span>{c.permission}</span><span>Cooldown: {c.cooldown_seconds}s</span></div>
          <div className="table-actions"><button className="secondary-button" type="button" disabled={busy||loading} onClick={()=>select(c)}>{c.editable?"Configure":"View"}</button></div>
        </article>)}</div>
        {!loading&&!visible.length&&<p>No matching commands.</p>}
      </section>
    </div>
  </div>;
}
