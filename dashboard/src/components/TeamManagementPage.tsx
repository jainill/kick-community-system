import { ResponsiveTable } from "./UiControls";
import { uiConfirm } from "./UiDialog";
import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import { ShieldCheck, UserPlus, RefreshCw, KeyRound, UserCheck, UserX, LoaderCircle } from "lucide-react";
import { createTeamAccount, listTeamAccounts, setTeamAccountActive, updateTeamPermissions, resetTeamPassword, type TeamAccount } from "../services/api";
import "./team-management.css";

function messageFor(error: unknown, fallback: string): string {
  if (typeof error === "object" && error !== null && "response" in error) {
    const response = (error as { response?: { data?: { detail?: unknown } } }).response;
    if (typeof response?.data?.detail === "string") return response.data.detail;
  }
  return fallback;
}

export default function TeamManagementPage() {
  const [accounts, setAccounts] = useState<TeamAccount[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [actionAccount, setActionAccount] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [editingPermissions, setEditingPermissions] = useState<number | null>(null);
  const [selection, setSelection] = useState<string[]>([]);
  const [resetAccount, setResetAccount] = useState<number | null>(null);
  const [newPassword, setNewPassword] = useState("");
  const alive = useRef(true);
  const pending = useRef(false);

  async function reload() {
    setLoading(true);
    try {
      const result = await listTeamAccounts();
      if (alive.current) { setAccounts(result.accounts); setError(""); }
    } catch (err) {
      if (alive.current) setError(messageFor(err, "Unable to load team accounts."));
    } finally {
      if (alive.current) setLoading(false);
    }
  }

  useEffect(() => {
    alive.current = true;
    void reload();
    return () => { alive.current = false; };
  }, []);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending.current) return;
    const cleaned = username.trim().toLowerCase();
    if (!cleaned || /\s/.test(cleaned)) { setError("Username cannot contain spaces."); return; }
    if (password.length < 12) { setError("Password must be at least 12 characters."); return; }
    pending.current = true; setBusy(true); setError(""); setNotice("");
    try {
      await createTeamAccount({ username: cleaned, password, role: "moderator" });
      if (!alive.current) return;
      setUsername(""); setPassword("");
      setNotice(`Created Moderator account ${cleaned}.`);
      await reload();
    } catch (err) {
      if (alive.current) setError(messageFor(err, "Could not create the account."));
    } finally {
      pending.current = false;
      if (alive.current) setBusy(false);
    }
  }

  async function changeStatus(account: TeamAccount) {
    if (account.role === "owner" || pending.current) return;
    const next = !account.is_active;
    if (!await uiConfirm(`${next ? "Activate" : "Deactivate"} ${account.username}?${next ? "" : " All of their current sessions will be revoked."}`)) return;
    pending.current = true; setActionAccount(account.id); setError(""); setNotice("");
    try {
      await setTeamAccountActive(account.id, next);
      if (!alive.current) return;
      setNotice(`${account.username} ${next ? "activated" : "deactivated"}.`);
      await reload();
    } catch (err) {
      if (alive.current) setError(messageFor(err, "Could not change account status."));
    } finally {
      pending.current = false;
      if (alive.current) setActionAccount(null);
    }
  }

  const availableTabs = [
    ["overview", "Overview"], ["community", "Community"],
    ["giveaways", "Giveaways"], ["points-shop", "Points & Shop"],
    ["slot-queue", "Slot Queue"], ["bonus-hunts", "Bonus Hunts"],
    ["predictions", "Discord Predictions"],
    ["tournaments", "Tournaments"], ["commands", "Commands & Timers"],
    ["settings", "Settings"], ["audit-logs", "Audit Logs"],
  ] as const;

  async function savePermissions(accountId: number) {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError(""); setNotice("");
    try {
      await updateTeamPermissions(accountId, selection);
      if (!alive.current) return;
      setEditingPermissions(null);
      setNotice("Permissions saved. Moderator must log in again if permissions changed.");
      await reload();
    } catch (err) {
      if (alive.current) setError(messageFor(err, "Failed to update permissions."));
    } finally { pending.current = false; if (alive.current) setBusy(false); }
  }

  async function submitPasswordReset(event: FormEvent<HTMLFormElement>, accountId: number) {
    event.preventDefault();
    if (pending.current) return;
    if (newPassword.length < 12) { setError("Password must be at least 12 characters."); return; }
    if (!await uiConfirm("Reset this Moderator's password and revoke active sessions?")) return;
    pending.current = true; setBusy(true); setError(""); setNotice("");
    try {
      await resetTeamPassword(accountId, newPassword);
      if (!alive.current) return;
      setResetAccount(null); setNewPassword("");
      setNotice("Password reset. All current sessions revoked.");
    } catch (err) {
      if (alive.current) setError(messageFor(err, "Password reset failed."));
    } finally { pending.current = false; if (alive.current) setBusy(false); }
  }

  return (
    <div className="kcms-team-page">
      <div className="welcome kcms-compact-welcome">
        <div className="eyebrow">STREAMER OWNER / ACCESS CONTROL</div>
        <h2>Team Management</h2>
        <p>Invite operational staff with separate dashboard accounts. Accounts belong only to this streamer.</p>
      </div>
      {error && <p className="error-message" role="alert">{error}</p>}
      {notice && <p className="kcms-team-notice" role="status">{notice}</p>}
      <div className="content-card kcms-team-create">
        <div className="section-heading"><div><h3><UserPlus size={18} aria-hidden="true"/> Create account</h3><p>Use a unique password and share it privately. Only the Owner can manage accounts.</p></div></div>
        <form onSubmit={handleCreate} autoComplete="off">
          <div className="kcms-team-form">
            <label>Username<input value={username} onChange={e => setUsername(e.target.value)} minLength={1} maxLength={100} required autoComplete="off" placeholder="example_moderator" /></label>
            <label>Role<input value="Moderator" readOnly /></label>
            <label>Password<input type="password" value={password} onChange={e => setPassword(e.target.value)} minLength={12} maxLength={256} required autoComplete="new-password" placeholder="12 characters minimum" /></label>
          </div>
          <button type="submit" className="action-button" disabled={busy || actionAccount !== null}>{busy ? "Creating..." : "Create Team Account"}</button>
        </form>
      </div>
      <div className="content-card">
        <div className="section-heading"><div><h3><ShieldCheck size={18} aria-hidden="true"/> Team accounts</h3><p>Deactivating an account revokes its active sessions immediately.</p></div><button type="button" className="nv-neutral-button" onClick={() => void reload()} disabled={loading || busy || actionAccount !== null}><RefreshCw size={15} aria-hidden="true"/> Refresh</button></div>
        {loading ? <p>Loading team accounts...</p> : accounts.length === 0 ? <p>No accounts found.</p> : (
          <div className="table-wrapper"><ResponsiveTable className="streamer-table"><thead><tr><th>Username</th><th>Role</th><th>Status</th><th>Created</th><th>Action</th></tr></thead><tbody>
          {accounts.map(account => <Fragment key={account.id}>
            <tr>
              <td><strong>{account.username}</strong></td>
              <td>{account.role.charAt(0).toUpperCase() + account.role.slice(1)}</td>
              <td><span className={`status ${account.is_active ? "active-status" : "suspended-status"}`}>{account.is_active ? "Active" : "Inactive"}</span></td>
              <td>{account.created_at ? new Date(account.created_at).toLocaleString() : "-"}</td>
              <td>{account.role === "owner" ? "Protected Owner" : <div className="table-actions sv-compact-actions">
                <button type="button" className="secondary-button" disabled={busy || actionAccount !== null} aria-expanded={editingPermissions === account.id} onClick={() => { setEditingPermissions(editingPermissions === account.id ? null : account.id); setSelection(account.tab_permissions || []); setResetAccount(null); setNewPassword(""); }} title="Permissions" aria-label="Permissions"><ShieldCheck size={17} aria-hidden="true"/></button>
                <button type="button" className="secondary-button" disabled={busy || actionAccount !== null} aria-expanded={resetAccount === account.id} onClick={() => { setResetAccount(resetAccount === account.id ? null : account.id); setEditingPermissions(null); setNewPassword(""); }} title="Reset Password" aria-label="Reset Password"><KeyRound size={17} aria-hidden="true"/></button>
                <button type="button" className={`nv-team-status ${account.is_active ? "danger-button" : "secondary-button"}`} disabled={actionAccount !== null || busy} onClick={() => void changeStatus(account)} title={actionAccount === account.id ? "Updating..." : account.is_active ? "Deactivate" : "Activate"} aria-label={actionAccount === account.id ? "Updating account" : account.is_active ? "Deactivate" : "Activate"} aria-busy={actionAccount === account.id}>{actionAccount === account.id ? <LoaderCircle size={17} aria-hidden="true"/> : account.is_active ? <UserX size={17} aria-hidden="true"/> : <UserCheck size={17} aria-hidden="true"/>}</button>
              </div>}</td>
            </tr>
            {account.role !== "owner" && (editingPermissions === account.id || resetAccount === account.id) && <tr className="kcms-team-inline-editor"><td colSpan={5} style={{ padding: "14px 18px", background: "var(--elevated)" }}>
              <strong>{editingPermissions === account.id ? `Permissions for ${account.username}` : `Reset password for ${account.username}`}</strong>
            {editingPermissions === account.id && <div style={{ display: "grid", gap: 12, marginTop: 12 }}>
              <p>Select tabs visible to this Moderator. Owner-only account management is never delegable. Permissions also apply to authenticated API routes.</p>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(165px,1fr))", gap: 10 }}>
                {availableTabs.map(([tab,label]) => <label key={tab} className="nv-inline-switch" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <input type="checkbox" role="switch" checked={selection.includes(tab)} onChange={e => setSelection(v => e.target.checked ? [...v,tab] : v.filter(t => t !== tab))}/>{label}
                </label>)}
              </div>
              <button className="action-button" type="button" disabled={busy} onClick={() => void savePermissions(account.id)}>Save Permissions</button>
            </div>}
            {resetAccount === account.id && <form onSubmit={event => void submitPasswordReset(event, account.id)} style={{ display: "grid", gap: 8, marginTop: 12 }}>
              <label>New password (12+ characters)<input type="password" required minLength={12} maxLength={256} autoComplete="new-password" value={newPassword} onChange={e => setNewPassword(e.target.value)} /></label>
              <button className="action-button" type="submit" disabled={busy}>Reset Password & Revoke Sessions</button>
            </form>}
            </td></tr>}
          </Fragment>)}
          </tbody></ResponsiveTable></div>
        )}

      </div>
      <div className="content-card kcms-team-permissions"><h3>Role permissions</h3>
        <div className="kcms-team-roles">
          <div><strong>Owner</strong><p>Manages team accounts, streamer integrations, settings and all streamer operations.</p></div>
          <div><strong>Moderator</strong><p>Can access only the tabs granted by this streamer's Owner. Sensitive financial and account actions remain independently restricted.</p></div>
        </div>
        <p className="kcms-team-footnote">Access is enforced by backend permissions. Some moderator-specific controls in older dashboard modules may still require UI updates.</p>
      </div>
    </div>
  );
}
