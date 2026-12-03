import { useEffect, useState, type FormEvent } from "react";
import { api } from "../services/api";

type Rules = {
  chat_enabled: boolean; chat_points: number; chat_interval_seconds: number;
  daily_enabled: boolean; daily_points: number; reset_hour_utc: number; daily_cap: number;
};
type NumericKey = Exclude<keyof Rules, "chat_enabled" | "daily_enabled">;
const fields: {key: NumericKey; label: string; min: number; max: number}[] = [
  { key: "chat_points", label: "Points per eligible message", min: 0, max: 100000 },
  { key: "chat_interval_seconds", label: "Minimum earning interval (seconds)", min: 1, max: 86400 },
  { key: "daily_points", label: "Daily reward points", min: 0, max: 100000 },
  { key: "reset_hour_utc", label: "Daily reset hour (UTC)", min: 0, max: 23 },
  { key: "daily_cap", label: "Automatic points per day (0 = unlimited)", min: 0, max: 10000000 },
];
function errorText(e: unknown) {
  const detail = (e as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" ? detail : "Request failed. Check permissions, values and connection.";
}
export default function EconomyRewardsPanel() {
  const [rules, setRules] = useState<Rules | null>(null);
  const [saved, setSaved] = useState<Rules | null>(null);
  const [canManage, setCanManage] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [advanced, setAdvanced] = useState(false);
  useEffect(() => {
    if (!expanded) return;
    let active = true;
    api.get("/points-shop/economy").then(({data}) => {
      if (active) { setRules(data.rules); setSaved(data.rules); setCanManage(data.can_manage); setError(""); }
    }).catch(e => { if (active) setError(errorText(e)); });
    return () => { active = false; };
  }, [expanded]);
  async function save(e: FormEvent) {
    e.preventDefault(); if (!rules || !canManage || busy) return;
    if (fields.some(f => !Number.isInteger(rules[f.key]) || rules[f.key] < f.min || rules[f.key] > f.max)) {
      setAdvanced(true); setError("Enter whole numbers within the displayed limits. Check advanced settings too."); return;
    }
    setBusy(true); setError(""); setNotice("");
    try { const {data} = await api.put("/points-shop/economy", rules); setRules(data.rules); setSaved(data.rules); setNotice("Economy rules saved."); }
    catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  function numberField(key: NumericKey, label?: string) {
    const f = fields.find(field => field.key === key)!;
    if (!rules) return null;
    return <label key={key}>{label ?? f.label}<input disabled={busy || !canManage} type="number" min={f.min} max={f.max} step={1} value={Number.isNaN(rules[key]) ? "" : rules[key]} onChange={e => setRules({...rules,[key]:e.target.value === "" ? NaN : Number(e.target.value)})}/></label>;
  }
  function toggle(key: "chat_enabled" | "daily_enabled", label: string, description: string) {
    if (!rules) return null;
    return <label style={{display:"flex",alignItems:"center",justifyContent:"space-between",gap:16,cursor:canManage ? "pointer" : "default"}}>
      <span><strong>{label}</strong><span style={{display:"block",fontSize:12,opacity:.75,marginTop:4}}>{description}</span></span>
      <input disabled={busy || !canManage} type="checkbox" role="switch" checked={rules[key]} style={{width:20,height:20,flexShrink:0,accentColor:"#14b8a6"}} onChange={e => setRules({...rules,[key]:e.target.checked})}/>
    </label>;
  }
  const sectionStyle = {borderBottom:"1px solid rgba(148,163,184,.2)",padding:"14px 0"};
  return <div className="content-card">
    <div className="section-heading"><div><h3>Economy & Rewards</h3><p>Manage points for active Kick chatters.</p></div><button type="button" className="secondary-button" aria-expanded={expanded} onClick={() => setExpanded(x => !x)}>{expanded ? "Close" : "Open Settings"}</button></div>
    {expanded && <>
      {error && <div role="alert" className="error-message">{error}</div>}{notice && <p role="status">{notice}</p>}
      {rules && <><form onSubmit={save} noValidate>
        <fieldset style={{border:0,padding:0,margin:0,minWidth:0}}>
          <div style={sectionStyle}>
            {toggle("chat_enabled","Automatic chat points","Reward approved registered viewers for participating in chat.")}
            {rules.chat_enabled && <><div className="form-grid" style={{marginTop:12}}>{numberField("chat_points","Points per reward")}{numberField("chat_interval_seconds","Reward interval (seconds)")}</div><p>60 seconds = 1 minute. Points are awarded on eligible messages after the interval, not for passive watch time.</p></>}
          </div>
          <div style={sectionStyle}>
            {toggle("daily_enabled","Daily rewards","Award a bonus on the first eligible message each day.")}
            {rules.daily_enabled && <div className="form-grid" style={{marginTop:12}}>{numberField("daily_points","Daily bonus points")}</div>}
          </div>
          <div style={sectionStyle}>
            <button type="button" className="secondary-button" aria-expanded={advanced} aria-controls="economy-advanced-settings" onClick={() => setAdvanced(x => !x)} style={{width:"100%",textAlign:"left",display:"flex",justifyContent:"space-between",alignItems:"center",gap:12}}><span><strong>Advanced settings</strong><span style={{display:"block",fontSize:12,opacity:.75,marginTop:4}}>Daily points limit and reset time</span></span><span aria-hidden="true">{advanced ? "▴" : "▾"}</span></button>
            <div id="economy-advanced-settings" hidden={!advanced}>
              <div className="form-grid" style={{marginTop:12}}>{numberField("daily_cap","Daily points limit (0 = unlimited)")}{numberField("reset_hour_utc","Daily reset hour (UTC, 0–23)")}</div>
              <p>The daily limit includes automatic chat and daily bonus points, not manual points adjustments.</p>
            </div>
          </div>
          <p>Only approved registered members earn rewards. Commands and broadcaster messages do not count.</p>
          {canManage && <div className="table-actions"><button className="action-button" disabled={busy} type="submit">Save settings</button><button className="secondary-button" disabled={busy} type="button" onClick={() => setRules(saved)}>Discard changes</button></div>}
        </fieldset>
        {!canManage && <p>Read-only access. Only owners and authorized administrators can change these rules.</p>}
      </form>
      </>}
    </>}
  </div>;
}
