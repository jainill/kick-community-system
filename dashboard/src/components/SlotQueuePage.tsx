import { Pencil, Check, X } from "lucide-react";
import { useDashboardTab } from "../services/useDashboardRoute";
import { ThemedSelect, ResponsiveTable } from "./UiControls";
import AnimatedValue from "./AnimatedValue";
import MessagePreview from "./MessagePreview";
import { uiConfirm, uiPrompt, uiSlotChoice } from "./UiDialog";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "../services/api";
import { useRequestGate } from "./useRequestGate";

type QueueStatus = "all" | "completed" | "removed";
type SlotRequest = {
  id: number; user_id: number; kick_username: string; slot_name: string;
  status: string; created_at: string | null; completed_at: string | null;
};
type QueueSettings = {
  slot_command: string; slot_command_enabled: boolean; cooldown_minutes: number; prevent_duplicate_slots: boolean;
  discord_guild_masked: string; can_edit_discord_guild: boolean;
  discord_channel_id: string; discord_notification_enabled: boolean;
  discord_message_template: string;
};
type Delivery = {
  id: number; status: string; attempts: number; last_error: string | null;
  created_at: string | null;
};
type Pick = { request_id: number; kick_username: string; slot_name: string; candidate_count: number };

const errorText = (error: unknown): string => {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" ? detail : "Request failed. Check server and permissions.";
};
const formatted = (date: string | null) => date ? new Date(date).toLocaleString() : "-";

export default function SlotQueuePage() {
  const [activePanel, setActivePanel] = useState<"manual" | "commands" | "deliveries" | null>(null);
  const openPanel = (panel: "manual" | "commands" | "deliveries") => {
    setError("");
    setActivePanel(panel);
  };
  const [settings, setSettings] = useState<QueueSettings | null>(null);
  const [lastPick, setLastPick] = useState<Pick | null>(null);
  const [requests, setRequests] = useState<SlotRequest[]>([]);
  const [history, setHistory] = useState<SlotRequest[]>([]);
  const [deliveries, setDeliveries] = useState<Delivery[]>([]);
  const [username, setUsername] = useState("");
  const [slotName, setSlotName] = useState("");
  const [historyStatus, setHistoryStatus] = useState<QueueStatus>("all");
  const [queueTab, setQueueTab] = useDashboardTab<"pending" | "history">("queue", "pending");
  const [guildEdit, setGuildEdit] = useState(false);
  const [newGuild, setNewGuild] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const readGate = useRequestGate("slot-queue");
  async function refresh() {
    const read=readGate.begin();if(!read)return;
    const config={signal:read.signal,timeout:15000};
    setLoading(true); setError("");
    try {
      const [s, q, h, d, pick] = await Promise.all([
        api.get<{ settings: QueueSettings }>("/slot-queue/settings", config),
        api.get<{ requests: SlotRequest[] }>("/slot-queue/requests", { ...config, params: { status: "pending", limit: 200 } }),
        api.get<{ requests: SlotRequest[] }>("/slot-queue/requests", { ...config, params: { status: "all", limit: 100 } }),
        api.get<{ deliveries: Delivery[] }>("/slot-queue/notifications", config),
        api.get<{ selection: Pick | null }>("/slot-queue/last-pick", config),
      ]);
      if(!read.isCurrent())return;
      setSettings(s.data.settings);
      setRequests(q.data.requests);
      setHistory(h.data.requests.filter(x => x.status !== "pending"));
      setDeliveries(d.data.deliveries);
      setLastPick(pick.data.selection);
    } catch (err) { if(read.isCurrent())setError(errorText(err)); }
    finally { if(read.isCurrent())setLoading(false);read.finish(); }
  }

  useEffect(() => { void refresh(); }, []);

  // Automatically update pending slots without reloading the page.
  useEffect(() => {
    const poll = async () => {
      if(document.hidden)return;
      const read=readGate.begin(true);if(!read)return;
      try {
        const {data}=await api.get<{ requests: SlotRequest[] }>(
          "/slot-queue/requests",
          { params: { status: "pending", limit: 200 }, signal:read.signal, timeout:15000 }
        );
        if(read.isCurrent())setRequests(data.requests);
      } catch {
        // Keep the last visible queue if a background check fails.
      } finally { read.finish(); }
    };
    const timer=window.setInterval(()=>void poll(),2000);
    return()=>window.clearInterval(timer);
  }, [readGate]);

  async function saveSettings(event: FormEvent) {
    event.preventDefault(); if (!settings) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api.patch("/slot-queue/settings", {
        slot_command: settings.slot_command,
        slot_command_enabled: settings.slot_command_enabled,
        cooldown_minutes: settings.cooldown_minutes,
        prevent_duplicate_slots: settings.prevent_duplicate_slots,
        discord_channel_id: settings.discord_channel_id.trim() || null,
        discord_notification_enabled: settings.discord_notification_enabled,
        discord_message_template: settings.discord_message_template,
      });
      setNotice("Settings saved. Cooldown is now active for manual and Kick requests.");
      await refresh();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  async function saveGuild(event: FormEvent) {
    event.preventDefault();
    if (!/^\d{17,20}$/.test(newGuild)) { setError("Discord Server ID must be 17-20 digits."); return; }
    if (!await uiConfirm("Change the linked Discord server? Notifications will be disabled until you choose a channel in the new server. Ensure the bot is also invited there.")) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api.patch<{ message: string }>("/slot-queue/discord-server", { discord_guild_id: newGuild });
      setNewGuild(""); setGuildEdit(false); setNotice(result.data.message);
      await refresh();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  async function addRequest(event: FormEvent) {
    event.preventDefault(); if (!username.trim() || !slotName.trim()) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api.post<{ message: string }>("/slot-queue/requests", {
        kick_username: username.trim(), slot_name: slotName.trim(),
      });
      setNotice(result.data.message); setSlotName(""); setActivePanel(null); await refresh();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  async function changeRequest(id: number | null, action: "complete" | "remove" | "advance", confirmed=false) {
    const question = action === "remove" ? "Remove this pending request?" : "Mark the selected request completed?";
    if (!confirmed && !await uiConfirm(question)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api.post(action === "advance" ? "/slot-queue/advance" : `/slot-queue/requests/${id}/${action}`);
      setNotice(action === "remove" ? "Request removed." : "Request completed.");
      await refresh();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  async function editPendingRequest(request: SlotRequest) {
    const entered = await uiPrompt("Correct the pending slot name:", request.slot_name);
    if (entered === null) return;
    const name = entered.trim();
    if (!name || name.length > 150) {
      setError("Slot name must be between 1 and 150 characters.");
      return;
    }
    if (name === request.slot_name) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api.patch(`/slot-queue/requests/${request.id}`, { slot_name: name });
      setNotice("Pending slot corrected. Queue position remains unchanged. Earlier Discord notifications are not edited.");
      await refresh();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  async function pickRandom() {
    if (!requests.length) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api.post<{ request: SlotRequest; candidate_count: number }>("/slot-queue/pick-random");
      const selected=result.data.request;
      setLastPick({request_id:selected.id,kick_username:selected.kick_username,slot_name:selected.slot_name,candidate_count:result.data.candidate_count});
      setNotice("Random slot selected. The request remains in the pending queue until you complete or remove it.");
      const choice=await uiSlotChoice({name:selected.slot_name,username:selected.kick_username,count:result.data.candidate_count});
      if(choice) await changeRequest(selected.id,choice,true);
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  async function clearHistory() {
    const scope = historyStatus;
    if (!await uiConfirm(`Permanently delete ${scope === "all" ? "all completed and removed" : scope} slot history for this streamer? Pending requests will stay.`)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api.delete<{ deleted: number }>("/slot-queue/history", { params: { status: scope } });
      setNotice(`Deleted ${result.data.deleted} historical request(s). Pending requests remain unchanged.`);
      await refresh();
    } catch (err) { setError(errorText(err)); }
    finally { setBusy(false); }
  }

  const filteredHistory = historyStatus === "all" ? history : history.filter(x => x.status === historyStatus);

  return <>
    <div className="kcms-slot-hero">
      <div><span className="kcms-mini-label">LIVE QUEUE</span><h2>Slot Queue</h2><p>Pick, manage and complete viewer slot requests.</p></div>
      <div className="kcms-slot-hero-stats" role="tablist" aria-label="Slot queue views">
        <button type="button" role="tab" aria-selected={queueTab === "pending"} onClick={() => setQueueTab("pending")} className={queueTab === "pending" ? "kcms-queue-tab-active" : ""} style={{ cursor: "pointer", background: queueTab === "pending" ? "var(--selected)" : "transparent", border: queueTab === "pending" ? "1px solid var(--volt)" : "1px solid var(--border)", borderRadius: 12, padding: "12px 24px", color: "inherit", display: "grid", gap: 4, minWidth: 115, textAlign: "center" }}><strong><AnimatedValue value={requests.length}/></strong><span>Pending</span></button>
        <button type="button" role="tab" aria-selected={queueTab === "history"} onClick={() => setQueueTab("history")} className={queueTab === "history" ? "kcms-queue-tab-active" : ""} style={{ cursor: "pointer", background: queueTab === "history" ? "var(--selected)" : "transparent", border: queueTab === "history" ? "1px solid var(--volt)" : "1px solid var(--border)", borderRadius: 12, padding: "12px 24px", color: "inherit", display: "grid", gap: 4, minWidth: 115, textAlign: "center" }}><strong><AnimatedValue value={history.length}/></strong><span>History</span></button>
      </div>
    </div>
    {error && <div className="error-message dashboard-error">{error}</div>}
    {notice && <div className="content-card"><p>{notice}</p></div>}

    {queueTab === "pending" && <>
    <div className="content-card" style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
      <button type="button" className="action-button" onClick={() => openPanel("manual")}>+ Add Manual Slot Request</button>
      <button type="button" className="secondary-button" onClick={() => openPanel("commands")}>Chat Commands &amp; Notifications</button>
      <button type="button" className="secondary-button" onClick={() => openPanel("deliveries")}>Discord Delivery Messages ({deliveries.length})</button>
    </div>
    <div className="content-card kcms-slot-picker" style={{ display: "grid", gap: 16 }}>
      <div className="section-heading" style={{ marginBottom: 0 }}>
        <div>
          <h3>Live Slot Picker</h3>
          <p>{requests.length} pending slot{requests.length === 1 ? "" : "s"} ready to pick</p>
        </div>
        <button type="button" className="secondary-button" disabled={busy || loading} onClick={() => void refresh()}>{loading ? "Loading..." : "Refresh"}</button>
      </div>
      <div className="nv-slot-picker-actions"><button type="button" className="action-button" disabled={busy || !requests.length} onClick={() => void pickRandom()}>
        {busy ? "Working..." : "Pick Random Slot"}
      </button>
      {lastPick && <button type="button" className="nv-neutral-button" disabled={busy} onClick={async () => {
        setBusy(true);
        try {
          const pending=requests.find(r=>r.id===lastPick.request_id);
          const choice=await uiSlotChoice({name:pending?.slot_name ?? lastPick.slot_name,username:pending?.kick_username ?? lastPick.kick_username,count:lastPick.candidate_count}, Boolean(pending));
          if(choice && pending) await changeRequest(pending.id,choice,true);
        } finally {setBusy(false);}
      }}>Review last pick</button>}</div>
      <p style={{ margin: 0, fontSize: 13, opacity: .8 }}>Pick a slot to review it in a dialog without changing the queue.</p>
      <details open>
        <summary style={{ cursor: "pointer", fontWeight: 600 }}>Pending Queue ({requests.length})</summary>
        <div style={{ paddingTop: 12 }}>
          <div className="table-actions" style={{ marginBottom: 12 }}>
            <button type="button" className="secondary-button" disabled={busy || !requests.length} onClick={() => void changeRequest(null, "advance")}>Complete Oldest</button>
          </div>
          {requests.length === 0 ? <p>No pending requests.</p> : <div className="table-wrapper"><ResponsiveTable className="streamer-table">
            <thead><tr><th>#</th><th>Viewer</th><th>Slot</th><th>Requested</th><th>Actions</th></tr></thead>
            <tbody>{requests.map((request, index) => <tr key={request.id}>
              <td>#{index + 1}</td><td>{request.kick_username}</td><td>{request.slot_name}</td><td>{formatted(request.created_at)}</td>
              <td><div className="table-actions sv-compact-actions">
                <button type="button" disabled={busy} className="nv-neutral-button" onClick={() => void editPendingRequest(request)} title="Edit Slot" aria-label="Edit Slot"><Pencil size={17} aria-hidden="true"/></button>
                <button type="button" disabled={busy} className="action-button" onClick={() => void changeRequest(request.id, "complete")} title="Complete" aria-label="Complete"><Check size={17} aria-hidden="true"/></button>
                <button type="button" disabled={busy} className="danger-button" onClick={() => void changeRequest(request.id, "remove")} title="Remove" aria-label="Remove"><X size={17} aria-hidden="true"/></button>
              </div></td>
            </tr>)}</tbody>
          </ResponsiveTable></div>}
        </div>
      </details>
    </div>


    </>}
    {queueTab === "history" && <div className="content-card">
      <details open className="nv-queue-history">
        <summary style={{ cursor: "pointer", fontWeight: 600 }}>Queue History ({history.length} recent)</summary>
        <p>Showing the newest finished requests. You can permanently clear completed or removed requests. Pending requests are never cleared here.</p>
        <div className="table-actions nv-history-filters">
          <label>Filter <ThemedSelect value={historyStatus} onChange={e => setHistoryStatus(e.target.value as QueueStatus)}><option value="all">All finished</option><option value="completed">Completed</option><option value="removed">Removed</option></ThemedSelect></label>
          <button type="button" className="danger-button" disabled={busy || !filteredHistory.length} onClick={() => void clearHistory()}>Clear {historyStatus === "all" ? "All History" : historyStatus === "completed" ? "Completed History" : "Removed History"}</button>
        </div>
        {filteredHistory.length === 0 ? <p>No queue history.</p> : <div className="table-wrapper"><ResponsiveTable className="streamer-table">
          <thead><tr><th>Kick</th><th>Slot</th><th>Status</th><th>Requested</th><th>Finished</th></tr></thead>
          <tbody>{filteredHistory.map(x => <tr key={x.id}><td>{x.kick_username}</td><td>{x.slot_name}</td><td>{x.status}</td><td>{formatted(x.created_at)}</td><td>{formatted(x.completed_at)}</td></tr>)}</tbody>
        </ResponsiveTable></div>}
      </details>
    </div>}



    {activePanel && <div role="presentation" style={{ position: "fixed", inset: 0, zIndex: 2000, background: "rgba(0,0,0,.66)", display: "flex", justifyContent: "center", alignItems: "center", padding: 16 }} onMouseDown={e => { if (e.target === e.currentTarget && !busy) setActivePanel(null); }}>
      <section className="nv-slot-panel" role="dialog" aria-modal="true" aria-labelledby="kcms-slot-dialog-title" style={{ width: "min(820px,100%)", maxHeight: "min(88vh,950px)", overflowY: "auto", padding: 20, borderRadius: 16, background: "var(--card-bg, var(--card))", color: "inherit", border: "1px solid var(--border)", boxShadow: "none" }}>
        <div className="section-heading" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
          <h3 id="kcms-slot-dialog-title">{activePanel === "manual" ? "Add Manual Slot Request" : activePanel === "commands" ? "Chat Commands & Discord Notifications" : `Discord Delivery Messages (${deliveries.length})`}</h3>
          <button type="button" className="nv-neutral-button" disabled={busy} onClick={() => setActivePanel(null)} aria-label="Close panel">Close</button>
        </div>
        {error && <div className="error-message dashboard-error" role="alert">{error}</div>}
        {notice && <p role="status">{notice}</p>}
        {activePanel === "manual" && <div>
        <p>Only approved members of this streamer can be added. The same cooldown applies as Kick chat.</p>
        <form onSubmit={addRequest}><div className="form-grid">
          <label>Kick Username<input required maxLength={100} value={username} onChange={e => setUsername(e.target.value)} placeholder="Registered Kick username" /></label>
          <label>Slot Name<input required maxLength={150} value={slotName} onChange={e => setSlotName(e.target.value)} placeholder="Example: Gates of Olympus" /></label>
        </div><button className="action-button nv-form-submit" type="submit" disabled={busy}>{busy ? "Saving..." : "Add to Queue"}</button></form>
        </div>}
        {activePanel === "commands" && <div>
        {!settings ? <p>Loading settings...</p> : <>
          <form onSubmit={saveSettings} style={{ marginTop: 18 }}>
            <div className="form-grid">
              <label>Slot command<input required maxLength={30} value={settings.slot_command} onChange={e => setSettings({ ...settings, slot_command: e.target.value })} placeholder="!sc" /></label>
              <label>Kick slot command<ThemedSelect value={settings.slot_command_enabled ? "enabled" : "disabled"} onChange={e => setSettings({ ...settings, slot_command_enabled: e.target.value === "enabled" })}><option value="enabled">Enabled</option><option value="disabled">Disabled</option></ThemedSelect></label>
              <label>Cooldown (minutes, 0 = no wait)<input required type="number" min="0" max="10080" step="1" value={settings.cooldown_minutes} onChange={e => setSettings({ ...settings, cooldown_minutes: Number(e.target.value) })} /></label>
              <div className="nv-switch-field"><span>Same Slot Call Prevention</span> <button type="button" role="switch" aria-label="Same Slot Call Prevention" aria-checked={settings.prevent_duplicate_slots} onClick={() => setSettings({ ...settings, prevent_duplicate_slots: !settings.prevent_duplicate_slots })}>{settings.prevent_duplicate_slots ? "ON" : "OFF"}</button><small>Prevent duplicate pending slot names across viewers.</small></div>
              <label>Slot notifications<ThemedSelect value={settings.discord_notification_enabled ? "enabled" : "disabled"} onChange={e => setSettings({ ...settings, discord_notification_enabled: e.target.value === "enabled" })}><option value="disabled">Disabled</option><option value="enabled">Enabled</option></ThemedSelect><small className="sv-input-description">Select the slot-request announcement channel in Streamer Settings. This page keeps the command and cooldown options.</small></label>
              <label>Discord message template<input maxLength={2000} required value={settings.discord_message_template} onChange={e => setSettings({ ...settings, discord_message_template: e.target.value })} /></label>
            </div>
            <MessagePreview message={settings.discord_message_template} label="Discord slot notification preview"/>
            <p style={{ fontSize: 13 }}>While the newest request is pending, the cooldown applies. Finishing it releases the viewer immediately. Template fields: {"{kick_username}"}, {"{slot_name}"}, {"{position}"}.</p>
            <button className="action-button" type="submit" disabled={busy}>{busy ? "Saving..." : "Save Settings"}</button>
          </form>
          <div style={{ borderTop: "1px solid var(--border)", marginTop: 18, paddingTop: 16 }}>
            <div className="section-heading">
              <div><strong>Discord Server: {settings.discord_guild_masked}</strong><p>Only the streamer owner can change the linked server. Notifications will be disabled after a change.</p></div>
              {settings.can_edit_discord_guild && <button className="secondary-button" type="button" onClick={() => setGuildEdit(x => !x)}>{guildEdit ? "Cancel" : "Change Server"}</button>}
            </div>
            {guildEdit && settings.can_edit_discord_guild && <form onSubmit={saveGuild}>
              <label>New Discord Server ID<input required value={newGuild} onChange={e => setNewGuild(e.target.value)} placeholder="17 to 20 digit server ID" maxLength={20} /></label>
              <div className="table-actions"><button className="action-button" type="submit" disabled={busy}>Save New Server ID</button></div>
            </form>}
          </div>
        </>}
        </div>}
        {activePanel === "deliveries" && <div>
        <p>Sent by the running Discord bot. These records are separate from slot queue history.</p>
        {deliveries.length === 0 ? <p>No deliveries recorded.</p> : <div className="table-wrapper"><ResponsiveTable className="streamer-table">
          <thead><tr><th>ID</th><th>Status</th><th>Attempts</th><th>Created</th><th>Error</th></tr></thead>
          <tbody>{deliveries.map(x => <tr key={x.id}><td>#{x.id}</td><td>{x.status}</td><td>{x.attempts}</td><td>{formatted(x.created_at)}</td><td>{x.last_error || "-"}</td></tr>)}</tbody>
        </ResponsiveTable></div>}
        </div>}
      </section>
    </div>}
  </>;
}
