import { useEffect, useRef, useState, type FormEvent } from "react";
import { getLiveChatIdentity, getLiveChatMessages, sendLiveChatMessage, type LiveChatMessage } from "../services/api";

export default function LiveKickChat({ canSend }: { canSend: boolean }) {
  const open = true;
  const [botName, setBotName] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    setBotName(null);
    if (canSend) void getLiveChatIdentity().then(result => { if (active) setBotName(result.kick_username); }).catch(() => {});
    return () => { active = false; };
  }, [canSend]);
  const [messages, setMessages] = useState<LiveChatMessage[]>([]);
  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState("");
  const [paused, setPaused] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const scroller = useRef<HTMLDivElement | null>(null);
  const busy = useRef(false);

  useEffect(() => {
    if (!open) return;
    let active = true;
    const refresh = async () => {
      if (busy.current || document.hidden) return;
      busy.current = true;
      try {
        const result = await getLiveChatMessages();
        if (active) { setMessages(result.messages || []); setError(""); }
      } catch { if (active) setError("Live chat unavailable. Check backend and login."); }
      finally { busy.current = false; }
    };
    void refresh();
    const interval = window.setInterval(() => { void refresh(); }, 2000);
    return () => { active = false; window.clearInterval(interval); };
  }, [open]);

  useEffect(() => {
    if (open && !paused && !search && scroller.current) {
      scroller.current.scrollTop = scroller.current.scrollHeight;
    }
  }, [messages, open, paused, search]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!draft.trim() || sending) return;
    setSending(true);
    setError("");
    try {
      await sendLiveChatMessage(draft.trim());
      setDraft("");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Message could not be sent.");
    } finally { setSending(false); }
  }

  const filtered = messages.filter(m =>
    `${m.username} ${m.content}`.toLocaleLowerCase().includes(search.toLocaleLowerCase())
  );
  return (
    <div className="kcms-chat-widget">
      <div className="kcms-chat-window">
          <div className="kcms-chat-header">
            <strong>Live Kick Chat</strong>
            <span className="kcms-chat-muted">Live · 2s</span>
          </div>
          <div className="kcms-chat-tools">
            <input aria-label="Search recent chat" placeholder="Search chat" value={search} onChange={e => setSearch(e.target.value)} />
            <button onClick={() => setPaused(!paused)}>{paused ? "Resume scroll" : "Pause scroll"}</button>
          </div>
          <div ref={scroller} className="kcms-chat-messages" aria-live="off">
            {filtered.length ? filtered.map(m => (
              <div className="kcms-chat-line" key={m.id}>
                <span className="kcms-chat-time">{new Date(m.created_at).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"})}</span>{" "}
                <strong>{m.username}:</strong> <span className="kcms-chat-content">{m.content}</span>
              </div>
            )) : <p className="kcms-chat-muted">No recent messages. New Kick messages appear here.</p>}
          </div>
          {error && <p className="kcms-chat-error">{error}</p>}
          {canSend ? (
            <form className="kcms-chat-send" onSubmit={submit}>
              <input aria-label="Send chat message" style={{marginTop: 0}} maxLength={500} value={draft} onChange={e => setDraft(e.target.value)} placeholder={botName ? `Send as ${botName}` : "Send as StreamVoltBot"} />
              <button type="submit" disabled={sending || !draft.trim()}>{sending ? "..." : "Send"}</button>
            </form>
          ) : <p className="kcms-chat-muted kcms-chat-footer">Read-only for moderators</p>}
          <p className="kcms-chat-muted kcms-chat-footer">Recent messages only · cleared on backend restart</p>
        </div>
    </div>
  );
}
