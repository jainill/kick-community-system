import { uiConfirm } from "./UiDialog";
import { useEffect, useState } from "react";
import { api } from "../services/api";

type KickStatus = {
  connected: boolean;
  kick_username: string | null;
  kick_user_id: string | null;
  can_manage: boolean;
  configured: boolean;
  scopes: string[];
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

  async function refresh() {
    try {
      const result = await api.get<KickStatus>("/kick/integration/status");
      setStatus(result.data);
      setError("");
    } catch (err) { setError(errText(err)); }
  }

  useEffect(() => { void refresh(); }, []);

  async function connect() {
    setBusy(true); setError("");
    try {
      const response = await api.post<{ authorization_url: string }>("/kick/integration/authorize");
      const url = new URL(response.data.authorization_url);
      if (url.origin !== "https://id.kick.com") throw new Error("Unexpected authorization destination");
      window.location.assign(url.toString());
    } catch (err) { setError(errText(err)); setBusy(false); }
  }

  async function disconnect() {
    if (!await uiConfirm("Disconnect Kick from this streamer? Incoming Kick chat events will stop being routed here.")) return;
    setBusy(true); setError("");
    try { await api.post("/kick/integration/disconnect"); await refresh(); }
    catch (err) { setError(errText(err)); }
    finally { setBusy(false); }
  }

  return <div className="content-card" style={{ padding: "14px 18px" }}>
    <div className="section-heading" style={{ marginBottom: expanded ? 12 : 0 }}>
      <div><strong>Kick Connection</strong><p style={{ margin: "4px 0" }}>
        {status?.connected ? `Connected: @${status.kick_username}` : "Not connected to Kick"}
      </p></div>
      <div className="table-actions">
        {status?.can_manage && !status.connected && <button type="button" className="action-button" onClick={() => void connect()} disabled={busy || !status.configured}>Connect Kick</button>}
        <button type="button" className="secondary-button" onClick={() => { setExpanded(x => !x); void refresh(); }}>{expanded ? "Hide details" : "Details"}</button>
      </div>
    </div>
    {error && <p className="error-message">{error}</p>}
    {expanded && <div>
      {!status?.configured && <p>Set KICK_CLIENT_ID, KICK_CLIENT_SECRET and KICK_REDIRECT_URI in the backend environment first.</p>}
      {status?.connected && <p>Kick channel ID: {status.kick_user_id}. Granted permissions: {status.scopes.join(", ") || "Not available"}.</p>}
      <p>Connecting Kick authorizes the channel. Webhook subscriptions and public webhook delivery must be configured separately.</p>
      {status?.can_manage && status.connected && <button type="button" className="danger-button" disabled={busy} onClick={() => void disconnect()}>Disconnect Kick</button>}
    </div>}
  </div>;
}
