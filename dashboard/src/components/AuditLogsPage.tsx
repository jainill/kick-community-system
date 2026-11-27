import { useCallback, useEffect, useMemo, useState } from "react";
import { getAuditLogHistory, type KcmsAuditLog, type Streamer } from "../services/api";

type Props = { mode: "streamer" | "platform"; streamers: Streamer[] };

function formatDate(raw: string | null) {
  if (!raw) return "Unknown date";
  const d = new Date(raw);
  return Number.isNaN(d.getTime()) ? raw : d.toLocaleString();
}

export default function AuditLogsPage({ mode, streamers }: Props) {
  const [streamerId, setStreamerId] = useState("");
  const [logs, setLogs] = useState<KcmsAuditLog[]>([]);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const records = await getAuditLogHistory(mode, streamerId ? Number(streamerId) : undefined);
      setLogs(records);
    } catch (err: unknown) {
      const e = err as { response?: { data?: { detail?: string } } };
      setError(e.response?.data?.detail || "Unable to load audit logs. Check your session and backend.");
    } finally { setLoading(false); }
  }, [mode, streamerId]);

  useEffect(() => { void refresh(); }, [refresh]);

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return logs;
    return logs.filter(log => [log.action, log.target_type, log.target_id, log.source,
      log.actor_role, String(log.streamer_id ?? "")].some(value => String(value || "").toLowerCase().includes(term)));
  }, [logs, search]);

  return <div className="kcms-audit-page">
    <div className="welcome">
      <div className="eyebrow">ACCOUNTABILITY / HISTORY</div>
      <h2>Audit Logs</h2>
      <p>{mode === "platform" ? "Platform-wide actions across streamers, including system events."
        : "Actions recorded for your streamer workspace. Clearing overview activity does not delete these records."}</p>
    </div>
    <div className="content-card">
      <div className="section-heading">
        <div><h3>Recorded activity</h3><p>Most recent 200 entries. Read-only.</p></div>
        <button className="secondary-button" onClick={() => void refresh()} disabled={loading}>
          {loading ? "Loading..." : "Refresh logs"}
        </button>
      </div>
      <div className="kcms-audit-controls">
        <label>Search actions
          <input value={search} onChange={e => setSearch(e.target.value)} placeholder="Search action, source, target..." />
        </label>
        {mode === "platform" && <label>Streamer
          <select value={streamerId} onChange={e => setStreamerId(e.target.value)}>
            <option value="">All streamers</option>
            {streamers.map(s => <option key={s.id} value={s.id}>{s.name} (#{s.id})</option>)}
          </select>
        </label>}
      </div>
      {error && <p className="error-message" role="alert">{error}</p>}
      {!loading && !error && filtered.length === 0 && <p>No matching audit records found.</p>}
      <div className="table-wrapper">
        <table className="streamer-table">
          <thead><tr><th>Date & time</th><th>Action</th>{mode === "platform" && <th>Streamer</th>}<th>Target</th><th>Actor / Source</th></tr></thead>
          <tbody>{filtered.map(log => <tr key={log.id}>
            <td>{formatDate(log.created_at)}</td>
            <td><strong>{log.action.replace(/_/g," ")}</strong></td>
            {mode === "platform" && <td>{streamers.find(s => s.id === log.streamer_id)?.name || (log.streamer_id ? `#${log.streamer_id}` : "Platform")}</td>}
            <td>{[log.target_type, log.target_id].filter(Boolean).join(" #") || "—"}</td>
            <td>{log.actor_role || "System"}<small>{log.source || "—"}</small></td>
          </tr>)}</tbody>
        </table>
      </div>
    </div>
  </div>;
}
