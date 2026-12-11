import { ThemedSelect, ResponsiveTable } from "./UiControls";
import MessagePreview from "./MessagePreview";
import { useEffect, useState } from "react";
import { api } from "../services/api";

type Kind = "points_rewards" | "shop_purchase";
type Notice = { enabled: boolean; channel_id: string; message_template: string };
type Delivery = {id:number;event_type:string;status:string;created_at:string;content:string;attempts:number};
type Channel = { id: string; name: string };
const kinds: Kind[] = ["points_rewards", "shop_purchase"];
export default function EconomyNotificationSettings() {
  const [settings, setSettings] = useState<Record<Kind, Notice> | null>(null);
  const [channels, setChannels] = useState<Channel[]>([]);
  const [interval, setIntervalSeconds] = useState(0);
  const [error, setError] = useState("");
  const [channelError, setChannelError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [deliveries,setDeliveries]=useState<Delivery[]>([]);
  const [deliveryError,setDeliveryError]=useState("");
  async function refreshDeliveries(){setDeliveryError("");try{const {data}=await api.get<{deliveries:Delivery[]}>("/points-shop/notification-deliveries");setDeliveries(data.deliveries);}catch{setDeliveryError("Could not load delivery status.");}}
  useEffect(() => {
    let active = true;
    void api.get<{ settings: Record<Kind, Notice>; reward_interval_seconds: number }>("/points-shop/notifications")
      .then(({data}) => { if(active) {setSettings(data.settings); setIntervalSeconds(data.reward_interval_seconds);} })
      .catch(() => { if(active) setError("Could not load economy notifications."); });
    void api.get<{ channels: Channel[] }>("/points-shop/notification-channels")
      .then(({data}) => { if(active) setChannels(data.channels); })
      .catch(() => { if(active) setChannelError("Discord channel list unavailable."); });
    return () => { active = false; };
  }, []);
  function change(kind: Kind, patch: Partial<Notice>) {
    setSettings(old => old ? {...old, [kind]: {...old[kind], ...patch}} : old);
  }
  async function save(kind: Kind) {
    if(!settings) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await api.put(`/points-shop/notifications/${kind}`, settings[kind]);
      setMessage("Notification settings saved.");
      const {data} = await api.get<{settings: Record<Kind, Notice>; reward_interval_seconds: number}>("/points-shop/notifications");
      setSettings(old => old ? {...old,[kind]:data.settings[kind]} : data.settings);
      setIntervalSeconds(data.reward_interval_seconds);
    } catch(err) {
      const e = err as {response?: {data?: {detail?: string}}};
      setError(typeof e.response?.data?.detail === "string" ? e.response.data.detail : "Could not save notification settings.");
    } finally {setBusy(false);}
  }
  return <div className="content-card nv-economy-notifications"><h3>Discord Points &amp; Shop Announcements</h3>
    {error && <p className="error-message" role="alert">{error}</p>}
    {channelError && <p className="error-message">{channelError}</p>}
    {message && <p role="status">{message}</p>}
    {settings && kinds.map(kind => <section className="nv-notification-group" key={kind}>
      <h4>{kind === "points_rewards" ? "Points rewards" : "Shop purchases"}</h4>
      <label className="nv-notification-toggle"><span>Enabled</span><input type="checkbox" role="switch" checked={settings[kind].enabled} onChange={e=>change(kind,{enabled:e.target.checked})}/></label>
      <label>Discord channel<ThemedSelect value={settings[kind].channel_id} onChange={e=>change(kind,{channel_id:e.target.value})}>
        <option value="">Select channel</option>
        {settings[kind].channel_id && !channels.some(c=>c.id===settings[kind].channel_id) && <option value={settings[kind].channel_id}>Saved channel (unavailable)</option>}
        {channels.map(c=><option key={c.id} value={c.id}>#{c.name}</option>)}
      </ThemedSelect></label>
      <p className="nv-info-panel">{kind === "points_rewards" ? `Automatically grouped using the Economy & Rewards interval (${interval} seconds at last refresh). Daily bonuses are listed separately.` : "Queued immediately after a successful Kick chat purchase."}</p>
      <label>Custom message (empty = default)<textarea rows={3} maxLength={500} value={settings[kind].message_template} onChange={e=>change(kind,{message_template:e.target.value})}/>
        <small>{kind === "points_rewards" ? "Required: {rewards}" : "Required: {kick_username}, {item_name}, {points}. Optional: {purchase_id}."}</small></label>
      <MessagePreview message={settings[kind].message_template} fallback="Default template (resolved by delivery service)."/>
      <button className="action-button nv-compact-save" disabled={busy || (settings[kind].enabled && !settings[kind].channel_id)} onClick={()=>void save(kind)}>Save {kind === "points_rewards" ? "Points" : "Purchase"} Notifications</button>
    </section>)}
    <div className="section-heading nv-delivery-header"><h4>Recent deliveries</h4><button type="button" className="nv-neutral-button" onClick={()=>void refreshDeliveries()}>Refresh delivery status</button></div>
    {deliveryError&&<p className="error-message">{deliveryError}</p>}
    <div className="kcms-bounded-list nv-deliveries"><ResponsiveTable className="streamer-table"><thead><tr><th>Type</th><th>Status</th><th>Message</th><th>Time</th></tr></thead><tbody>{deliveries.map(d=><tr key={d.id}><td>{d.event_type.replaceAll("_"," ")}</td><td>{d.status}</td><td>{d.content}</td><td>{new Date(d.created_at).toLocaleString()}</td></tr>)}</tbody></ResponsiveTable></div>
    <p>Uncertain sends are not automatically repeated. A failed notification never repeats the purchase or reward.</p>
  </div>;
}
