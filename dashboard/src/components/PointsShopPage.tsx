import { ThemedSelect, ResponsiveTable } from "./UiControls";
import AnimatedValue from "./AnimatedValue";
import { uiConfirm } from "./UiDialog";
import EconomyRewardsPanel from "./EconomyRewardsPanel";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  getPointsOverview,
  getPointsMembers,
  getPointsLeaderboard,
  adjustMemberPoints,
  getMemberPointsTransactions,
  getShopItems,
  createShopItem,
  updateShopItem,
  getShopPurchases,
  fulfillShopPurchase,
  refundShopPurchase,
  type PointsOverview,
  type PointsMember,
  type LeaderboardMember,
  type PointsTransaction,
  type ShopItem,
  type ShopItemInput,
  type ShopLimitPeriod,
  type ShopPurchase,
} from "../services/api";

type PurchaseStatus = "all" | "pending" | "fulfilled" | "refunded";
type ShopForm = {
  name: string;
  description: string;
  price: string;
  inventory: string;
  purchase_command: string;
  per_user_limit: string;
  per_user_limit_period: ShopLimitPeriod,
  global_purchase_limit: string;
  enabled: boolean;
};

const emptyShopForm: ShopForm = {
  name: "", description: "", price: "0", inventory: "", purchase_command: "",
  per_user_limit: "", per_user_limit_period: "lifetime", global_purchase_limit: "", enabled: true,
};

function errorMessage(error: unknown): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" ? detail : "Request failed. Check your connection and permissions.";
}

function optionalNonNegativeInteger(value: string, label: string): number | null {
  if (!value.trim()) return null;
  const number = Number(value);
  if (!Number.isSafeInteger(number) || number < 0) throw new Error(`${label} must be a whole number of 0 or more.`);
  return number;
}

function formatDate(value: string | null): string {
  return value ? new Date(value).toLocaleString() : "-";
}

export default function PointsShopPage() {
  const [overview, setOverview] = useState<PointsOverview | null>(null);
  const [members, setMembers] = useState<PointsMember[]>([]);
  const [leaderboard, setLeaderboard] = useState<LeaderboardMember[]>([]);
  const [shopItems, setShopItems] = useState<ShopItem[]>([]);
  const [purchases, setPurchases] = useState<ShopPurchase[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [memberSearch, setMemberSearch] = useState("");
  const [purchaseStatus, setPurchaseStatus] = useState<PurchaseStatus>("all");
  const [purchaseSearch, setPurchaseSearch] = useState("");
  const [selectedMember, setSelectedMember] = useState<PointsMember | null>(null);
  const [adjustAmount, setAdjustAmount] = useState("");
  const [adjustDescription, setAdjustDescription] = useState("");
  const [transactionMember, setTransactionMember] = useState<PointsMember | null>(null);
  const [transactions, setTransactions] = useState<PointsTransaction[]>([]);
  const [loadingTransactions, setLoadingTransactions] = useState(false);
  const [showShopForm, setShowShopForm] = useState(false);
  const [editingShopItem, setEditingShopItem] = useState<number | null>(null);
  const [shopForm, setShopForm] = useState<ShopForm>(emptyShopForm);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [points, people, ranks, items, orders] = await Promise.all([
        getPointsOverview(), getPointsMembers(), getPointsLeaderboard(10),
        getShopItems(true), getShopPurchases(),
      ]);
      setOverview(points);
      setMembers(people.members || []);
      setLeaderboard(ranks.leaderboard || []);
      setShopItems(items.items || []);
      setPurchases(orders.purchases || []);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);

  async function submitAdjustment(event: FormEvent) {
    event.preventDefault();
    if (!selectedMember) return;
    const amount = Number(adjustAmount);
    if (!Number.isSafeInteger(amount) || amount === 0) {
      setError("Enter a nonzero whole number. Use a negative number to deduct points.");
      return;
    }
    if (!adjustDescription.trim()) { setError("An adjustment reason is required."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      await adjustMemberPoints(selectedMember.user_id, amount, adjustDescription.trim());
      setSelectedMember(null); setAdjustAmount(""); setAdjustDescription("");
      setNotice("Member points updated.");
      await refresh();
      if (transactionMember?.user_id === selectedMember.user_id) {
        const data = await getMemberPointsTransactions(selectedMember.user_id);
        setTransactions(data.transactions || []);
      }
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }

  async function showTransactions(member: PointsMember) {
    setTransactionMember(member); setLoadingTransactions(true); setError("");
    try {
      const result = await getMemberPointsTransactions(member.user_id);
      setTransactions(result.transactions || []);
    } catch (err) { setError(errorMessage(err)); }
    finally { setLoadingTransactions(false); }
  }

  function openCreateShopForm() {
    setEditingShopItem(null); setShopForm({ ...emptyShopForm }); setShowShopForm(true);
  }

  function openEditShopForm(item: ShopItem) {
    setEditingShopItem(item.id);
    setShopForm({
      name: item.name, description: item.description || "", price: String(item.price),
      inventory: item.inventory === null ? "" : String(item.inventory),
      purchase_command: item.purchase_command || "",
      per_user_limit: item.per_user_limit === null ? "" : String(item.per_user_limit),
      per_user_limit_period: item.per_user_limit_period || "lifetime",
      global_purchase_limit: item.global_purchase_limit === null ? "" : String(item.global_purchase_limit),
      enabled: item.enabled,
    });
    setShowShopForm(true);
  }

  async function saveShopItem(event: FormEvent) {
    event.preventDefault();
    setError(""); setNotice("");
    let payload: ShopItemInput;
    try {
      if (!shopForm.name.trim()) throw new Error("Shop item name is required.");
      const price = optionalNonNegativeInteger(shopForm.price, "Price");
      if (price === null) throw new Error("Price is required.");
      if (shopForm.per_user_limit.trim() && Number(shopForm.per_user_limit) < 1)
        throw new Error("Per-user limit must be at least 1 or left empty.");
      if (shopForm.global_purchase_limit.trim() && Number(shopForm.global_purchase_limit) < 1)
        throw new Error("Global purchase limit must be at least 1 or left empty.");
      payload = {
        name: shopForm.name.trim(),
        description: shopForm.description.trim() || null,
        price,
        inventory: optionalNonNegativeInteger(shopForm.inventory, "Inventory"),
        enabled: shopForm.enabled,
        purchase_command: shopForm.purchase_command.trim() || null,
        per_user_limit: optionalNonNegativeInteger(shopForm.per_user_limit, "Per-user limit"),
        per_user_limit_period: shopForm.per_user_limit_period,
        global_purchase_limit: optionalNonNegativeInteger(shopForm.global_purchase_limit, "Global limit"),
      };
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid item details."); return;
    }
    setBusy(true);
    try {
      if (editingShopItem !== null) await updateShopItem(editingShopItem, payload);
      else await createShopItem(payload);
      setShowShopForm(false); setEditingShopItem(null);
      setNotice("Shop item saved successfully.");
      await refresh();
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }

  async function toggleShopItem(item: ShopItem) {
    setBusy(true); setError(""); setNotice("");
    try {
      await updateShopItem(item.id, { enabled: !item.enabled });
      setNotice(`${item.name} ${item.enabled ? "disabled" : "enabled"}.`);
      await refresh();
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }

  async function changePurchase(purchase: ShopPurchase, action: "fulfill" | "refund") {
    const prompt = action === "refund"
      ? `Refund ${purchase.total_price} points for purchase #${purchase.id} (${purchase.item_name})? This restores stock when inventory is tracked.${purchase.status === "fulfilled" ? " WARNING: This reward has already been fulfilled. Confirm its delivery has been handled before refunding." : ""}`
      : `Mark purchase #${purchase.id} (${purchase.item_name}) as fulfilled?`;
    if (!await uiConfirm(prompt)) return;
    setBusy(true); setError(""); setNotice("");
    try {
      if (action === "refund") await refundShopPurchase(purchase.id);
      else await fulfillShopPurchase(purchase.id);
      setNotice(`Purchase #${purchase.id} ${action === "refund" ? "refunded" : "fulfilled"}.`);
      await refresh();
    } catch (err) { setError(errorMessage(err)); }
    finally { setBusy(false); }
  }

  const filteredMembers = members.filter(member =>
    `${member.kick_username} ${member.rainbet_username || ""}`.toLowerCase().includes(memberSearch.toLowerCase())
  );
  const filteredPurchases = purchases.filter(p =>
    (purchaseStatus === "all" || p.status === purchaseStatus) &&
    `${p.kick_username} ${p.item_name} ${p.id}`.toLowerCase().includes(purchaseSearch.trim().toLowerCase())
  );

  return (
    <div className="kcms-points-studio">
      <div className="welcome kcms-studio-heading">
        <div className="eyebrow">COMMUNITY REWARDS</div>
        <h2>Points & Shop Management</h2>
        <p>Manage member balances, leaderboard rankings, shop rewards, and purchase fulfillment.</p>
      </div>
      <div className="table-actions">
        <button className="secondary-button" type="button" onClick={() => void refresh()} disabled={loading || busy}>
          {loading ? "Refreshing..." : "Refresh All"}
        </button>
      </div>
      {error && <div className="error-message dashboard-error" role="alert">{error}</div>}
      {notice && <p role="status">{notice}</p>}
      <div className="stat-grid">
        <div className="stat-card"><span>Total Points Balance</span><strong><AnimatedValue value={loading?null:overview?.points.total_balance??0} group/></strong><small>Points held by members</small></div>
        <div className="stat-card"><span>Total Points Earned</span><strong><AnimatedValue value={loading?null:overview?.points.total_earned??0} group/></strong><small>Lifetime points awarded</small></div>
        <div className="stat-card"><span>Total Points Spent</span><strong><AnimatedValue value={loading?null:overview?.points.total_spent??0} group/></strong><small>Lifetime spent or deducted</small></div>
      </div>

      <EconomyRewardsPanel />
      <div className="content-card">
        <div className="section-heading"><div><h3>Member Points ({filteredMembers.length})</h3><p>Search balances and adjust points for approved members.</p></div></div>
        <div className="form-grid" style={{marginBottom:16}}><label>Search members<input value={memberSearch} onChange={e => setMemberSearch(e.target.value)} placeholder="Kick or Rainbet username" /></label></div>
        {loading ? <p>Loading members...</p> : filteredMembers.length === 0 ? <p>No approved members found.</p> : (
          <div className="table-wrapper"><ResponsiveTable className="streamer-table"><thead><tr><th>Kick</th><th>Rainbet</th><th>Balance</th><th>Earned</th><th>Spent</th><th>Actions</th></tr></thead>
          <tbody>{filteredMembers.map(member => <tr key={member.user_id}>
            <td>{member.kick_username}</td><td>{member.rainbet_username || "-"}</td><td>{member.balance.toLocaleString()}</td><td>{member.lifetime_earned.toLocaleString()}</td><td>{member.lifetime_spent.toLocaleString()}</td>
            <td><div className="table-actions"><button type="button" className="secondary-button" onClick={() => { setSelectedMember(member); setAdjustAmount(""); setAdjustDescription(""); }}>Adjust</button>
            <button type="button" className="nv-neutral-button" onClick={() => void showTransactions(member)}>History</button></div></td>
          </tr>)}</tbody></ResponsiveTable></div>
        )}
        {selectedMember && <form className="create-form-card nv-points-editor" onSubmit={submitAdjustment}>
          <h3>Adjust Points: {selectedMember.kick_username}</h3>
          <p>Positive numbers award points. Negative numbers deduct points.</p>
          <div className="form-grid"><label>Amount<input required type="number" step="1" value={adjustAmount} onChange={e => setAdjustAmount(e.target.value)} placeholder="e.g. 100 or -50" /></label>
          <label>Reason<input required maxLength={500} value={adjustDescription} onChange={e => setAdjustDescription(e.target.value)} placeholder="Reason for adjustment" /></label></div>
          <div className="table-actions"><button className="action-button" disabled={busy} type="submit">{busy ? "Saving..." : "Save Adjustment"}</button>
          <button type="button" className="nv-neutral-button" onClick={() => setSelectedMember(null)}>Cancel</button></div>
        </form>}
        {transactionMember && <div className="content-card nv-points-editor">
          <div className="section-heading"><h3>Transactions: {transactionMember.kick_username}</h3><button type="button" className="nv-neutral-button" onClick={() => setTransactionMember(null)}>Close</button></div>
          {loadingTransactions ? <p>Loading transactions...</p> : transactions.length === 0 ? <p>No transactions recorded.</p> :
            <div className="table-wrapper"><ResponsiveTable className="streamer-table"><thead><tr><th>Date</th><th>Amount</th><th>Type</th><th>Description</th></tr></thead>
            <tbody>{transactions.map(t => <tr key={t.id}><td>{formatDate(t.created_at)}</td><td>{t.amount > 0 ? "+" : ""}{t.amount}</td><td>{t.transaction_type}</td><td>{t.description || "-"}</td></tr>)}</tbody></ResponsiveTable></div>}
        </div>}
      </div>

      <div className="content-card"><div className="section-heading"><div><h3>Top 10 Leaderboard</h3><p>Approved members ranked by points balance.</p></div></div>
        {loading ? <p>Loading leaderboard...</p> : leaderboard.length === 0 ? <p>No leaderboard entries yet.</p> :
          <div className="table-wrapper"><ResponsiveTable className="streamer-table"><thead><tr><th>Rank</th><th>Kick</th><th>Rainbet</th><th>Balance</th></tr></thead>
          <tbody>{leaderboard.map(member => <tr key={member.user_id}><td>#{member.rank}</td><td>{member.kick_username}</td><td>{member.rainbet_username || "-"}</td><td>{member.balance.toLocaleString()}</td></tr>)}</tbody></ResponsiveTable></div>}
      </div>

      <div className="content-card">
        <div className="section-heading"><div><h3>Shop Items ({shopItems.length})</h3><p>Create, edit, enable or disable rewards.</p></div>
          <button className="action-button" type="button" onClick={openCreateShopForm}>+ Add Reward</button></div>
        {loading ? <p>Loading shop...</p> : shopItems.length === 0 ? <p>No shop items yet.</p> :
          <div className="table-wrapper"><ResponsiveTable className="streamer-table"><thead><tr><th>Reward</th><th>Price</th><th>Inventory</th><th>Command</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>{shopItems.map(item => <tr key={item.id}>
            <td><strong>{item.name}</strong><small>{item.description || ""}</small></td><td>{item.price.toLocaleString()}</td><td>{item.inventory === null ? "Unlimited" : item.inventory}</td>
            <td>{item.purchase_command || "-"}</td><td><span className={`status ${item.enabled ? "active-status" : "suspended-status"}`}>{item.enabled ? "Enabled" : "Disabled"}</span></td>
            <td><div className="table-actions"><button type="button" className="nv-neutral-button" onClick={() => openEditShopForm(item)}>Edit</button>
              <button type="button" role="switch" aria-label={`Enable ${item.name}`} aria-checked={item.enabled} disabled={busy} onClick={() => void toggleShopItem(item)}>{item.enabled ? "Enabled" : "Disabled"}</button></div></td>
          </tr>)}</tbody></ResponsiveTable></div>}
        {showShopForm && <form className="create-form-card nv-points-editor" onSubmit={saveShopItem}>
          <h3>{editingShopItem === null ? "Create Shop Reward" : `Edit Shop Reward #${editingShopItem}`}</h3>
          <div className="form-grid">
            <label>Reward name *<input required maxLength={100} value={shopForm.name} onChange={e => setShopForm({ ...shopForm, name: e.target.value })} /></label>
            <label>Description<input value={shopForm.description} onChange={e => setShopForm({ ...shopForm, description: e.target.value })} /></label>
            <label>Price (points) *<input required type="number" min="0" step="1" value={shopForm.price} onChange={e => setShopForm({ ...shopForm, price: e.target.value })} /></label>
            <label>Inventory (empty = unlimited)<input type="number" min="0" step="1" value={shopForm.inventory} onChange={e => setShopForm({ ...shopForm, inventory: e.target.value })} /></label>
            <label>Purchase command<input maxLength={50} value={shopForm.purchase_command} onChange={e => setShopForm({ ...shopForm, purchase_command: e.target.value })} placeholder="!buyreward" /></label>
            <label>Per-user limit (empty = none)<input type="number" min="1" step="1" value={shopForm.per_user_limit} onChange={e => setShopForm({ ...shopForm, per_user_limit: e.target.value })} /></label>
            <label>Per-user limit period<ThemedSelect disabled={!shopForm.per_user_limit.trim()} value={shopForm.per_user_limit_period} onChange={e => setShopForm({ ...shopForm, per_user_limit_period: e.target.value as ShopLimitPeriod })}><option value="lifetime">Lifetime</option><option value="daily">Daily (UTC)</option><option value="weekly">Weekly (Monday UTC)</option><option value="monthly">Monthly (UTC)</option></ThemedSelect></label>
            <label>Global purchase limit (empty = none)<input type="number" min="1" step="1" value={shopForm.global_purchase_limit} onChange={e => setShopForm({ ...shopForm, global_purchase_limit: e.target.value })} /></label>
            </div>
          <label className="nv-reward-switch"><span>Reward enabled</span><input type="checkbox" role="switch" checked={shopForm.enabled} onChange={e=>setShopForm({...shopForm,enabled:e.target.checked})}/></label>
          <div className="table-actions"><button type="submit" disabled={busy} className="action-button">{busy ? "Saving..." : "Save Reward"}</button>
            <button type="button" className="nv-neutral-button" onClick={() => setShowShopForm(false)}>Cancel</button></div>
        </form>}
      </div>

      <div className="content-card"><div className="section-heading"><div><h3>Shop Purchases ({filteredPurchases.length})</h3><p>Review reward orders, fulfill them, or refund points.</p></div></div>
        <div className="form-grid nv-purchase-filters"><label>Filter purchases<ThemedSelect value={purchaseStatus} onChange={e => setPurchaseStatus(e.target.value as PurchaseStatus)}><option value="all">All purchases</option><option value="pending">Pending</option><option value="fulfilled">Fulfilled</option><option value="refunded">Refunded</option></ThemedSelect></label><label>Search purchase<input value={purchaseSearch} onChange={e => setPurchaseSearch(e.target.value)} placeholder="Kick name, reward, or ID" /></label></div>
        {loading ? <p>Loading purchases...</p> : filteredPurchases.length === 0 ? <p>No purchases found.</p> :
          <div className="table-wrapper"><ResponsiveTable className="streamer-table"><thead><tr><th>ID</th><th>Kick</th><th>Reward</th><th>Points</th><th>Purchased</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>{filteredPurchases.map(p => <tr key={p.id}><td>#{p.id}</td><td>{p.kick_username}</td><td>{p.item_name}</td><td>{p.total_price.toLocaleString()}</td><td>{formatDate(p.purchased_at)}</td>
            <td><span className={`status ${p.status === "fulfilled" ? "active-status" : "suspended-status"}`}>{p.status}</span></td>
            <td><div className="table-actions sv-purchase-actions">{p.status === "pending" && <button type="button" className="action-button" disabled={busy} onClick={() => void changePurchase(p, "fulfill")}>Fulfill</button>}
            {p.status !== "refunded" && <button type="button" className="danger-button" disabled={busy} onClick={() => void changePurchase(p, "refund")}>Refund</button>}</div></td>
          </tr>)}</tbody></ResponsiveTable></div>}
      </div>
    </div>
  );
}
