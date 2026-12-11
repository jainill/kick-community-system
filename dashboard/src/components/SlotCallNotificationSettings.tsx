import { ThemedSelect } from "./UiControls";
import { useEffect, useState } from "react";
import { api } from "../services/api";
import ActiveNotificationMessage from "./ActiveNotificationMessage";

type Channel = { id: string; name: string };
type Settings = {
  slot_command: string;
  slot_command_enabled: boolean;
  cooldown_minutes: number;
  discord_channel_id: string;
  discord_notification_enabled: boolean;
  discord_message_template: string;
};

/** Owner-facing destination configuration for *new slot requests only*. */
export default function SlotCallNotificationSettings() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [channels, setChannels] = useState<Channel[]>([]);
  const [channelError, setChannelError] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    const load = async () => {
      try {
        const [settingResponse, channelResponse] = await Promise.allSettled([
          api.get<{ settings: Settings }>("/slot-queue/settings"),
          api.get<{ channels: Channel[] }>("/giveaways/notification-channels"),
        ]);
        if (!live) return;
        if (settingResponse.status === "fulfilled") setSettings(settingResponse.value.data.settings);
        else setError("Could not load slot notification settings.");
        if (channelResponse.status === "fulfilled") setChannels(channelResponse.value.data.channels || []);
        else setChannelError("Discord channel list unavailable. Verify the Discord bot connection.");
      } finally { if (live) setLoading(false); }
    };
    void load();
    return () => { live = false; };
  }, []);

  async function save() {
    if (!settings) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api.patch("/slot-queue/settings", {
        slot_command: settings.slot_command,
        slot_command_enabled: settings.slot_command_enabled,
        cooldown_minutes: settings.cooldown_minutes,
        discord_channel_id: settings.discord_channel_id || null,
        discord_notification_enabled: settings.discord_notification_enabled,
        discord_message_template: settings.discord_message_template,
      });
      setNotice("Slot-request notification destination saved.");
    } catch (err) {
      const e = err as { response?: { data?: { detail?: string } } };
      setError(e.response?.data?.detail || "Could not save slot notification settings.");
    } finally { setBusy(false); }
  }

  return <div className="content-card">
    <div className="section-heading"><div>
      <h3>Discord Slot Call Announcements</h3>
      <p className="nv-info-panel">Select where new slot requests are announced. Picking, confirming, and completing slots do not create another announcement.</p>
    </div></div>
    {loading && <p>Loading slot notification settings...</p>}
    {error && <p className="error-message" role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {settings && <div className="nv-slot-notifications nv-form-stack"><div className="nv-notify-fields">
      <label>Notification channel
        <ThemedSelect value={settings.discord_channel_id || ""}
          onChange={e => setSettings({ ...settings, discord_channel_id: e.target.value })}>
          <option value="">No channel selected</option>
          {settings.discord_channel_id && !channels.some(c => c.id === settings.discord_channel_id) &&
            <option value={settings.discord_channel_id}>Previously saved channel ({settings.discord_channel_id})</option>}
          {channels.map(channel => <option key={channel.id} value={channel.id}>#{channel.name}</option>)}
        </ThemedSelect>
      </label>
      <label>Announcements
        <ThemedSelect value={settings.discord_notification_enabled ? "enabled" : "disabled"}
          onChange={e => setSettings({ ...settings, discord_notification_enabled: e.target.value === "enabled" })}>
          <option value="disabled">Disabled</option><option value="enabled">Enabled</option>
        </ThemedSelect>
      </label>
      </div><ActiveNotificationMessage saved={settings.discord_message_template} note="Edit this template in Slot Queue settings. Existing slot-call message rules are unchanged." />
      {channelError && <p className="error-message">{channelError}</p>}
      <div className="nv-notify-actions"><button type="button" className="action-button nv-compact-save" disabled={busy || !settings || (settings.discord_notification_enabled && !settings.discord_channel_id)} onClick={() => void save()}>{busy ? "Saving..." : "Save Slot Notification Channel"}</button></div>
    </div>}
  </div>;
}
