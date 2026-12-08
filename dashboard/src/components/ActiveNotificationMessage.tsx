export const GIVEAWAY_DEFAULT = "Giveaway winner: {kick_username} | Prize: {amount} {unit} | Giveaway #{giveaway_id} (streamer-confirmed payout)";
export const PREDICTION_DEFAULT = "🏅 **Bonus Hunt Predictions Results: {hunt}**\nFinal Balance: **{balance}**\nClosest: {balance_winners}\nHighest X: **{highest_x}**\nClosest: {highest_x_winners}";

export default function ActiveNotificationMessage({saved, fallback, note}: {saved: string | null; fallback?: string; note?: string}) {
  return <div style={{minWidth:0}}><strong>Currently active message</strong>
    {saved === null ? <p>Saved message not loaded.</p> : <>
      <small style={{display:"block",marginTop:6}}>{fallback !== undefined ? (saved.trim() ? "Saved custom template" : "Default template") : "Saved template"}</small>
      <div style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere",padding:12,marginTop:8,border:"1px solid var(--border)",borderRadius:8,background:"var(--card)",color:"var(--text)"}}>{saved.trim() || fallback || "No message configured."}</div>
      {note && <small>{note}</small>}
    </>}
  </div>;
}
