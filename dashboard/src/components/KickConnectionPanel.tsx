import { uiConfirm } from "./UiDialog";
import { useEffect, useRef, useState } from "react";
import { api } from "../services/api";

type KickStatus = {
  connected: boolean;
  kick_username: string | null;
  kick_user_id: string | null;
  can_manage: boolean;
  configured: boolean;
  scopes: string[];
};

type WebhookStatus = {
  state: "subscribed" | "missing" | "duplicate" | "unknown" | "disconnected";
  message: string;
  count: number | null;
};

function errText(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" ? detail : "Kick connection request failed. Check the backend logs.";
}

export default function KickConnectionPanel() {
  const [status, setStatus] = useState<KickStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const [webhook, setWebhook] = useState<WebhookStatus | null>(null);
  const [warning, setWarning] = useState("");
  const locked = useRef(false);

  async function refresh() {
    try {
      const result = await api.get<KickStatus>("/kick/integration/status");
      setStatus(result.data);
      setError("");
    } catch (err) { setError(errText(err)); }
  }

  useEffect(() => { void refresh(); }, []);

  async function checkWebhook(repair = false) {
    if (locked.current || !status?.can_manage || !status.connected) return;
    locked.current = true;
    setBusy(true); setError(""); setWebhook(null); setWarning("");
    try {
      if (repair && !await uiConfirm("Repair incoming Kick chat subscription for this connected channel? Existing duplicate chat subscriptions may be removed.")) return;
      const response = repair
        ? await api.post<WebhookStatus>("/kick/integration/webhook-repair", {}, { timeout: 90000 })
        : await api.get<WebhookStatus>("/kick/integration/webhook-status", { timeout: 60000 });
      setWebhook(response.data);
    } catch {
      setError("Kick subscription status could not be confirmed. Check status before retrying.");
    } finally { locked.current = false; setBusy(false); }
  }

  async function connect() {
    if (locked.current) return;
    locked.current = true;
    setBusy(true); setError("");
    try {
      const response = await api.post<{ authorization_url: string }>("/kick/integration/authorize");
      const url = new URL(response.data.authorization_url);
      if (url.origin !== "https://id.kick.com") throw new Error("Unexpected authorization destination");
      window.location.assign(url.toString());
    } catch (err) { setError(errText(err)); locked.current = false; setBusy(false); }
  }

  async function disconnect() {
    if (locked.current) return;
    locked.current = true;
    setBusy(true); setError(""); setWarning("");
    try {
      if (!await uiConfirm("Disconnect Kick from this streamer? Incoming Kick chat events will stop being routed here. StreamVolt will attempt to remove this channel's chat webhook subscriptions first.")) return;
      const response = await api.post<{warning?: string | null}>("/kick/integration/disconnect", {}, {timeout: 90000});
      setWebhook(null);
      await refresh();
      if (response.data.warning) setWarning(response.data.warning);
    } catch (err) { setError(errText(err)); }
    finally { locked.current = false; setBusy(false); }
  }

  return <div className="content-card" aria-busy={busy} style={{ padding: "14px 18px" }}>
    <div className="section-heading" style={{ marginBottom: expanded ? 12 : 0 }}>
      <div><strong>Kick Connection</strong><p style={{ margin: "4px 0" }}>
        {status?.connected ? `Connected: @${status.kick_username}` : "Not connected to Kick"}
      </p></div>
      <div className="table-actions">
        {status?.can_manage && !status.connected && <button type="button" className="action-button" onClick={() => void connect()} disabled={busy || !status.configured}>Connect Kick</button>}
        <button type="button" className="secondary-button" disabled={busy} onClick={() => { setExpanded(x => !x); setWebhook(null); void refresh(); }}>{expanded ? "Hide details" : "Details"}</button>
      </div>
    </div>
    {error && <p className="error-message">{error}</p>}
    {warning && <p role="alert" className="error-message">{warning}</p>}
    {expanded && <div>
      {!status?.configured && <p>Set KICK_CLIENT_ID, KICK_CLIENT_SECRET and KICK_REDIRECT_URI in the backend environment first.</p>}
      {status?.connected && <p>Kick channel ID: {status.kick_user_id}. Granted permissions: {status.scopes.join(", ") || "Not available"}.</p>}
      <p>Incoming chat requires a chat webhook subscription and a working public webhook URL in the Kick developer application.</p>
      {status?.can_manage && status.connected && <div className="nv-setup-section">
        <h4>Incoming chat webhook</h4>
        <p role="status">{busy ? "Kick request in progress…" : webhook ? webhook.message : "Check the subscription at Kick. Repair is available without reconnecting."}</p>
        <div className="table-actions">
          <button type="button" className="secondary-button" disabled={busy} onClick={() => void checkWebhook()}>Check status</button>
          <button type="button" className="action-button" disabled={busy} onClick={() => void checkWebhook(true)}>Repair subscription</button>
        </div>
      </div>}
      {status?.can_manage && status.connected && <button type="button" className="danger-button" disabled={busy} onClick={() => void disconnect()}>Disconnect Kick</button>}
    </div>}
  </div>;
}
