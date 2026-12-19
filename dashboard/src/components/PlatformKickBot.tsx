import { useEffect, useRef, useState } from "react";
import { api, type Streamer } from "../services/api";
import { eligibleBotStreamers, kickBotAuthorizationUrl } from "../services/platformKickBot";
import { ThemedSelect } from "./UiControls";
import { uiConfirm } from "./UiDialog";

type BotStatus = { connected: boolean; kick_username: string | null; scopes: string[] };

function actionError(error: unknown, fallback: string) {
  const status = (error as { response?: { status?: number } })?.response?.status;
  if (status === 401 || status === 403) return "Platform session or access is unavailable. Sign in again.";
  if (status === 503) return "Kick OAuth is not fully configured on the server.";
  if (status === 404) return "The selected active streamer no longer has a Kick channel. Refresh this section.";
  if (status === 409) return "The bot connection changed or the Kick identity does not match. Refresh and retry.";
  return fallback;
}

/** Uses only existing Platform Owner endpoints. Never receives or stores OAuth tokens. */
export default function PlatformKickBot() {
  const [status, setStatus] = useState<BotStatus | null>(null);
  const [streamers, setStreamers] = useState<Streamer[]>([]);
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const mounted = useRef(false);
  const locked = useRef(false);

  useEffect(() => {
    mounted.current = true;
    let live = true;
    const controller = new AbortController();
    async function load() {
      try {
        const result = await api.get<BotStatus>("/platform/kick-bot/status", { signal: controller.signal, timeout: 15000 });
        if (!live) return;
        setStatus(result.data);
      } catch (err) {
        if (live) setError(actionError(err, "Could not load the Platform Kick bot. Refresh this section to retry."));
      }
      try {
        if (!live) return;
        const result = await api.get<{ streamers: Streamer[] }>("/platform/streamers", { signal: controller.signal, timeout: 15000 });
        if (live) setStreamers(eligibleBotStreamers(result.data.streamers));
      } catch (err) {
        if (live) setError(actionError(err, "Could not load active Kick channels for the test message."));
      } finally {
        if (live) setLoading(false);
      }
    }
    void load();
    return () => { live = false; mounted.current = false; controller.abort(); };
  }, []);

  async function perform(action: "connect" | "refresh" | "disconnect" | "test") {
    if (locked.current || loading || !status) return;
    const target = streamers.find(streamer => String(streamer.id) === selected);
    if (action === "test" && !target) return;
    locked.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    let navigating = false;
    try {
      if (action === "disconnect" && !await uiConfirm("Disconnect the platform Kick bot? Chat replies and timers that use this bot will stop until it is reconnected.")) return;
      if (action === "test" && !await uiConfirm(`Send one public connectivity test message to ${target?.name} (${target?.slug})?`)) return;
      if (!mounted.current) return;
      if (action === "connect") {
        const response = await api.post<{ authorization_url: string }>("/platform/kick-bot/authorize", {}, { timeout: 15000 });
        const url = kickBotAuthorizationUrl(response.data.authorization_url);
        if (mounted.current) {
          window.location.assign(url);
          navigating = true;
        }
        return;
      }
      if (action === "refresh") {
        await api.post("/platform/kick-bot/refresh-identity", {}, { timeout: 30000 });
      } else if (action === "disconnect") {
        await api.post("/platform/kick-bot/disconnect", {}, { timeout: 15000 });
      } else {
        const response = await api.post<{ success: boolean }>(`/platform/kick-bot/test-send/${target!.id}`, {}, { timeout: 30000 });
        if (response.data.success !== true) throw new Error("Test delivery not confirmed");
        if (mounted.current) setMessage("Kick accepted one bot-account test message. Verify it in the selected channel.");
        return;
      }
      const response = await api.get<BotStatus>("/platform/kick-bot/status", { timeout: 15000 });
      if (mounted.current) {
        setStatus(response.data);
        setMessage(action === "refresh" ? "Kick bot identity refreshed." : "Platform Kick bot disconnected.");
      }
    } catch (err) {
      if (mounted.current) {
        if (action === "disconnect" || action === "refresh") setStatus(null);
        setError(actionError(err, action === "test"
          ? "Test delivery could not be confirmed. Check the channel before retrying."
          : "Kick bot request could not be completed. Refresh this section and check the server configuration."));
      }
    } finally {
      if (!navigating) {
        locked.current = false;
        if (mounted.current) setBusy(false);
      }
    }
  }

  return <section className="nv-setup-section" aria-label="Platform Kick Bot" aria-busy={loading || busy}>
    <h4>Platform Kick Bot</h4>
    <p>Connect the dedicated StreamVolt bot account, not a streamer's broadcasting account. It sends platform-managed chat replies and timers.</p>
    {error && <p role="alert" className="error-message">{error}</p>}
    {message && <p role="status">{message}</p>}
    {loading && <p role="status">Loading Kick bot configuration…</p>}
    {!loading && status && <>
      <div className="detail-grid">
        <div><small>Connection</small><strong>{status.connected ? "Connected" : "Not connected"}</strong></div>
        <div><small>Kick account</small><strong>{status.connected && status.kick_username ? `@${status.kick_username}` : "—"}</strong></div>
        <div><small>Granted permissions</small><strong>{status.scopes.join(", ") || "None"}</strong></div>
      </div>
      {!status.connected ? <button type="button" className="action-button" disabled={busy} onClick={() => void perform("connect")}>Connect Kick bot</button> :
        <>
          <div className="table-actions">
            <button type="button" className="secondary-button" disabled={busy} onClick={() => void perform("refresh")}>Refresh identity</button>
            <button type="button" className="danger-button" disabled={busy} onClick={() => void perform("disconnect")}>Disconnect bot</button>
          </div>
          <div className="nv-setup-section">
            <h4>Test chat delivery</h4>
            <p>Sends one fixed test message to the selected channel.</p>
            <label>Active streamer
              <ThemedSelect value={selected} onChange={event => setSelected(event.target.value)} disabled={busy || streamers.length === 0}>
                <option value="">Select streamer</option>
                {streamers.map(streamer => <option value={streamer.id} key={streamer.id}>{streamer.name} ({streamer.slug})</option>)}
              </ThemedSelect>
            </label>
            {streamers.length === 0 && <p>No active streamer with a Kick channel is available.</p>}
            <button type="button" className="action-button" disabled={busy || !streamers.some(streamer => String(streamer.id) === selected)} onClick={() => void perform("test")}>Send test message</button>
          </div>
        </>}
    </>}
  </section>;
}
