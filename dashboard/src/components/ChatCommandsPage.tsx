import { useEffect, useState } from "react";
import { getCustomChatCommands, saveCustomChatCommand, deleteCustomChatCommand,
  type CustomChatCommand, type CustomChatCommandInput } from "../services/api";

const blank: CustomChatCommandInput = {name:"!hello", aliases:[],response:"Hello {username}!",description:"",
  permission:"viewer",cooldown_seconds:5,enabled:true,timer_minutes:0};
export default function ChatCommandsPage() {
  const [items,setItems]=useState<CustomChatCommand[]>([]);
  const [form,setForm]=useState<CustomChatCommandInput>({...blank});
  const [editing,setEditing]=useState<number|null>(null);
  const [aliasText,setAliasText]=useState("");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  async function refresh(){try {const r=await getCustomChatCommands();setItems(r.commands);} catch(e:any){setError(e.response?.data?.detail||"Couldn't load chat commands.");}}
  useEffect(()=>{void refresh();},[]);
  function edit(c:CustomChatCommand){setEditing(c.id);setAliasText(c.aliases.join(", "));
    setForm({name:c.name,aliases:c.aliases,response:c.response,description:c.description,permission:c.permission,
      cooldown_seconds:c.cooldown_seconds,enabled:c.enabled,timer_minutes:c.timer_minutes});}
  function reset(){setEditing(null);setAliasText("");setForm({...blank});}
  async function save(){setError("");setBusy(true);try{await saveCustomChatCommand({...form,
    aliases:aliasText.split(",").map(s=>s.trim()).filter(Boolean)},editing??undefined);reset();await refresh();}
    catch(e:any){setError(e.response?.data?.detail||"Failed to save command.");}finally{setBusy(false);}}
  async function remove(id:number){if(!window.confirm("Delete this command?"))return;setBusy(true);
    try{await deleteCustomChatCommand(id);await refresh();if(editing===id)reset();}
    catch(e:any){setError(e.response?.data?.detail||"Failed to delete command.");}finally{setBusy(false);}}
  return <div>
    <div className="welcome"><div className="eyebrow">KCMS AUTOMATION</div><h2>Kick Chat Commands</h2>
      <p>Custom chatbot replies and scheduled announcements for this streamer. Built-in commands stay protected.</p></div>
    {error&&<p className="error-message">{error}</p>}
    <div className="content-card"><h3>{editing?`Edit Command #${editing}`:"Create Command"}</h3>
      <div className="form-grid">
        <label>Command<input value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder="!hello"/></label>
        <label>Aliases, comma separated<input value={aliasText} onChange={e=>setAliasText(e.target.value)} placeholder="!hi, !hey"/></label>
        <label>Permission<select value={form.permission} onChange={e=>setForm({...form,permission:e.target.value as CustomChatCommandInput["permission"]})}>
          <option value="viewer">Everyone</option><option value="moderator">Moderator or streamer</option><option value="broadcaster">Streamer only</option></select></label>
        <label>Cooldown (seconds)<input type="number" min="0" max="3600" value={form.cooldown_seconds}
          onChange={e=>setForm({...form,cooldown_seconds:Number(e.target.value)})}/></label>
        <label>Timer interval (minutes, 0 = off)<input type="number" min="0" max="1440" value={form.timer_minutes}
          onChange={e=>setForm({...form,timer_minutes:Number(e.target.value)})}/></label>
        <label>Description<input value={form.description} onChange={e=>setForm({...form,description:e.target.value})}/></label>
      </div>
      <label>Reply text<textarea rows={3} value={form.response} onChange={e=>setForm({...form,response:e.target.value})}/></label>
      <p>Variables: <code>{'{username}'}</code>, <code>{'{points}'}</code>, <code>{'{command}'}</code>, <code>{'{args}'}</code>. Timers send fixed text only.</p>
      <label style={{display:"flex",gap:8,alignItems:"center"}}><input type="checkbox" checked={form.enabled}
        onChange={e=>setForm({...form,enabled:e.target.checked})}/>Enabled</label>
      <div className="table-actions"><button className="action-button" disabled={busy} onClick={()=>void save()}>{busy?"Saving...":editing?"Update Command":"Create Command"}</button>
        {editing&&<button className="secondary-button" onClick={reset}>Cancel edit</button>}</div>
    </div>
    <div className="content-card"><div className="section-heading"><h3>Configured Commands ({items.length})</h3><button className="secondary-button" onClick={()=>void refresh()}>Refresh</button></div>
      <div className="table-wrapper"><table className="streamer-table"><thead><tr><th>Command</th><th>Reply</th><th>Permission</th><th>Timer</th><th>Status</th><th>Actions</th></tr></thead>
        <tbody>{items.map(c=><tr key={c.id}><td><strong>{c.name}</strong><small>{c.aliases.join(", ")}</small></td>
          <td>{c.response}</td><td>{c.permission}</td><td>{c.timer_minutes?`${c.timer_minutes} min`:"Off"}</td><td>{c.enabled?"Enabled":"Disabled"}</td>
          <td><div className="table-actions"><button className="secondary-button" onClick={()=>edit(c)}>Edit</button><button className="danger-button" disabled={busy} onClick={()=>void remove(c.id)}>Delete</button></div></td></tr>)}</tbody></table></div>
      {!items.length&&<p>No custom commands yet.</p>}
    </div>
  </div>;
}
