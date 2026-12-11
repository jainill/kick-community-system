import axios from "axios";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || (import.meta.env.DEV ? "http://localhost:8000" : "/api"),
  withCredentials: true,
  headers: { "Content-Type": "application/json" },
});

export async function platformLogin(username: string, password: string) {
  await api.post("/platform/auth/login", { username, password });
  const response = await api.get("/platform/auth/me");
  return response.data;
}

export async function streamerLogin(
  streamer_slug: string,
  username: string,
  password: string
) {
  await api.post("/auth/login", { streamer_slug, username, password });
  const response = await api.get("/auth/me");
  return response.data;
}

export async function platformLogout() {
  await api.post("/platform/auth/logout");
}

export async function streamerLogout() {
  await api.post("/auth/logout");
}


export type Streamer = {
  id: number;
  name: string;
  slug: string;
  kick_channel_id: string | null;
  discord_guild_id: string | null;
  is_active: boolean;
  created_at: string | null;
  updated_at: string | null;
};

export type CreateStreamerData = {
  name: string;
  slug: string;
  owner_username: string;
  owner_password: string;
  kick_channel_id?: string;
  discord_guild_id?: string;
};

export async function getStreamers() {
  const response = await api.get("/platform/streamers");
  return response.data;
}

export async function createStreamer(data: CreateStreamerData) {
  const response = await api.post("/platform/streamers", data);
  return response.data;
}

export async function updateStreamerStatus(
  streamerId: number,
  is_active: boolean
) {
  const response = await api.patch(
    `/platform/streamers/${streamerId}/status`,
    { is_active }
  );
  return response.data;
}

export async function getStreamerDetails(streamerId: number) {
  const response = await api.get(`/platform/streamers/${streamerId}`);
  return response.data;
}

export async function getStreamerAuditLogs(streamerId: number) {
  const response = await api.get(
    `/platform/streamers/${streamerId}/audit-logs`
  );
  return response.data;
}


export type DashboardOverview = {
  success: boolean;
  streamer: {
    id: number;
  };
  members: {
    total: number;
    approved: number;
    review: number;
  };
  points: {
    total_issued: number;
  };
  giveaways: {
    active: number;
  };
  recent_activity: {
    id: number;
    action: string;
    target_type: string | null;
    target_id: string | null;
    actor_role: string | null;
    source: string | null;
    created_at: string | null;
  }[];
};

export async function getDashboardOverview(): Promise<DashboardOverview> {
  const response = await api.get("/dashboard/overview");
  return response.data;
}



export type Member = {
  id: number;
  discord_id: string;
  kick_username: string | null;
  rainbet_username: string | null;
  status: "approved" | "review";
  created_at: string | null;
};

export type MembersResponse = {
  success: boolean;
  total: number;
  limit: number;
  offset: number;
  members: Member[];
};

export async function getMembers(params?: {
  status?: string;
  search?: string;
  limit?: number;
  offset?: number;
}): Promise<MembersResponse> {
  const response = await api.get("/users", { params });
  return response.data;
}

export async function updateMember(
  memberId: number,
  data: {
    kick_username?: string;
    rainbet_username?: string;
    status?: "approved" | "review";
  }
) {
  const response = await api.patch(`/users/${memberId}`, data);
  return response.data;
}


export type Giveaway = {
  id: number;
  keyword: string;
  is_active: boolean;
  winner_user_id: number | null;
  winner_rainbet_username: string | null;
  entry_count: number;
  created_at: string | null;
  ended_at: string | null;
  draw_count?: number;
  latest_draw_id?:number;
  winner_records?: {draw_id:number;draw_method:string;drawn_at:string;winners:{user_id:number;kick_username:string;rainbet_username:string|null}[]}[];
};

export async function getGiveawayHistory(includeDraws=false): Promise<{
  success: boolean;
  total: number;
  giveaways: Giveaway[];
}> {
  const response = await api.get("/giveaways/history",{params:{include_draws:includeDraws}});
  return response.data;
}

export type GiveawayPrize = {draw_id:number;user_id:number;giveaway_id:number;kick_username:string;rainbet_username:string|null;amount:string;unit:string;confirmed_at:string|null;draw_method:string|null;notification:string};
export async function getGiveawayPrizeHistory(offset=0,limit=50):Promise<{total:number;records:GiveawayPrize[]}> {
  const response = await api.get("/giveaways/prize-history", {params:{offset,limit}});
  return response.data;
}

export async function getActiveGiveaway() {
  const response = await api.get("/giveaways/active");
  return response.data;
}

export type GiveawayEntry = {
  id: number;
  kick_username: string;
  rainbet_username: string | null;
  user_id: number | null;
  entered_at: string | null;
  excluded?: boolean;
};

export async function getGiveawayEntries(giveawayId: number): Promise<{
  giveaway_id: number;
  keyword: string;
  is_active: boolean;
  entries: GiveawayEntry[];
  total: number;
}> {
  const response = await api.get(`/giveaways/${giveawayId}/entries`);
  return response.data;
}

export async function startGiveaway(keyword: string) {
  const response = await api.post("/giveaways", { keyword });
  return response.data;
}

export async function endGiveaway(giveawayId: number) {
  const response = await api.post(`/giveaways/${giveawayId}/end`);
  return response.data;
}

export async function drawGiveawayWinner(giveawayId: number, winnerCount = 1, requestId?:string, expectedPreviousDrawId?:number) {
  const response = await api.post(`/giveaways/${giveawayId}/draw`, { winner_count: winnerCount, request_id: requestId, expected_previous_draw_id:expectedPreviousDrawId });
  return response.data;
}

// =====================================
// POINTS & SHOP MANAGEMENT
// =====================================

export type PointsOverview = {
  success: boolean;
  points: {
    total_balance: number;
    total_earned: number;
    total_spent: number;
  };
};

export type PointsMember = {
  user_id: number;
  kick_username: string;
  rainbet_username: string | null;
  balance: number;
  lifetime_earned: number;
  lifetime_spent: number;
};

export type LeaderboardMember = PointsMember & {
  rank: number;
};

export type PointsTransaction = {
  id: number;
  amount: number;
  transaction_type: string;
  description: string | null;
  created_at: string | null;
};

export type ShopLimitPeriod = "lifetime" | "daily" | "weekly" | "monthly";

export type ShopItem = {
  id: number;
  name: string;
  description: string | null;
  price: number;
  inventory: number | null;
  enabled: boolean;
  purchase_command: string | null;
  per_user_limit: number | null;
  per_user_limit_period: ShopLimitPeriod;
  global_purchase_limit: number | null;
  options: Record<string, unknown> | unknown[] | null;
  created_at: string | null;
};

export type ShopItemInput = {
  name: string;
  description?: string | null;
  price: number;
  inventory?: number | null;
  enabled?: boolean;
  purchase_command?: string | null;
  per_user_limit?: number | null;
  per_user_limit_period?: ShopLimitPeriod;
  global_purchase_limit?: number | null;
  options?: Record<string, unknown> | unknown[] | null;
};

export type ShopPurchase = {
  id: number;
  user_id: number;
  kick_username: string;
  item_id: number;
  item_name: string;
  quantity: number;
  unit_price: number;
  total_price: number;
  status: "pending" | "fulfilled" | "refunded";
  fulfillment_notes: string | null;
  purchased_at: string | null;
  fulfilled_at: string | null;
  refunded_at: string | null;
};

// Points

export async function getPointsOverview(): Promise<PointsOverview> {
  const response = await api.get("/points-shop/points/overview");
  return response.data;
}

export async function getPointsMembers(search = ""): Promise<{
  success: boolean;
  members: PointsMember[];
}> {
  const response = await api.get("/points-shop/points/members", {
    params: { search },
  });
  return response.data;
}

export async function getPointsLeaderboard(limit = 10): Promise<{
  success: boolean;
  leaderboard: LeaderboardMember[];
}> {
  const response = await api.get("/points-shop/points/leaderboard", {
    params: { limit },
  });
  return response.data;
}

export async function adjustMemberPoints(
  userId: number,
  amount: number,
  description: string
) {
  const response = await api.post(
    `/points-shop/points/members/${userId}/adjust`,
    { amount, description }
  );
  return response.data;
}

export async function getMemberPointsTransactions(
  userId: number
): Promise<{
  success: boolean;
  transactions: PointsTransaction[];
}> {
  const response = await api.get(
    `/points-shop/points/members/${userId}/transactions`
  );
  return response.data;
}

// Shop items

export async function getShopItems(
  includeDisabled = true
): Promise<{
  success: boolean;
  items: ShopItem[];
}> {
  const response = await api.get("/points-shop/shop/items", {
    params: { include_disabled: includeDisabled },
  });
  return response.data;
}

export async function createShopItem(data: ShopItemInput) {
  const response = await api.post("/points-shop/shop/items", data);
  return response.data;
}

export async function updateShopItem(
  itemId: number,
  data: Partial<ShopItemInput>
) {
  const response = await api.patch(
    `/points-shop/shop/items/${itemId}`,
    data
  );
  return response.data;
}

// Shop purchases

export async function getShopPurchases(
  status?: "pending" | "fulfilled" | "refunded"
): Promise<{
  success: boolean;
  purchases: ShopPurchase[];
}> {
  const response = await api.get("/points-shop/shop/purchases", {
    params: status ? { status } : {},
  });
  return response.data;
}

export async function fulfillShopPurchase(purchaseId: number) {
  const response = await api.post(
    `/points-shop/shop/purchases/${purchaseId}/fulfill`
  );
  return response.data;
}

export async function refundShopPurchase(purchaseId: number) {
  const response = await api.post(
    `/points-shop/shop/purchases/${purchaseId}/refund`
  );
  return response.data;
}

// Giveaway management controls (owner/admin dashboard only).
export async function removeGiveawayEntry(giveawayId: number, entryId: number) {
  const response = await api.delete(`/giveaways/${giveawayId}/entries/${entryId}`);
  return response.data;
}

export async function clearGiveawayEntries(giveawayId: number) {
  const response = await api.delete(`/giveaways/${giveawayId}/entries`);
  return response.data;
}

export async function deleteCompletedGiveaway(giveawayId: number) {
  const response = await api.delete(`/giveaways/${giveawayId}`);
  return response.data;
}


// Advanced giveaway controls (Batch 2)
export async function setGiveawayPaused(giveawayId: number, paused: boolean) {
  const response = await api.patch(`/giveaways/${giveawayId}/pause`, { paused });
  return response.data;
}
export async function excludeGiveawayEntry(giveawayId: number, entryId: number) {
  const response = await api.post(`/giveaways/${giveawayId}/entries/${entryId}/exclude`);
  return response.data;
}
export async function restoreGiveawayParticipant(giveawayId: number, userId: number) {
  const response = await api.delete(`/giveaways/${giveawayId}/exclusions/${userId}`);
  return response.data;
}
export async function rerollGiveawayWinner(giveawayId: number, winnerCount = 1, requestId?:string, expectedPreviousDrawId?:number) {
  const response = await api.post(`/giveaways/${giveawayId}/reroll`, { winner_count: winnerCount, request_id: requestId, expected_previous_draw_id:expectedPreviousDrawId });
  return response.data;
}

export type LiveChatMessage = { id: string; username: string; content: string; created_at: string };

export async function getLiveChatMessages(): Promise<{ messages: LiveChatMessage[] }> {
  const response = await api.get("/dashboard/live-chat/messages");
  return response.data;
}

export async function getLiveChatIdentity(): Promise<{ kick_username: string | null }> {
  const response = await api.get("/dashboard/live-chat/identity");
  return response.data;
}

export async function sendLiveChatMessage(content: string): Promise<void> {
  await api.post("/dashboard/live-chat/send", { content });
}


export type GiveawayClaim = {
  draw_id: number;
  giveaway_id: number;
  user_id: number;
  kick_username: string;
  rainbet_username: string | null;
  status: "awaiting" | "expired" | "confirmed" | "paid_recorded" | "dismissed";
  deadline: string;
  confirmed_at: string | null;
  payout: { amount: string; unit: string; status: string } | null;
  notification: string | null;
};

export async function getGiveawayWinnerClaims(): Promise<{success: boolean; claims: GiveawayClaim[]}> {
  const response = await api.get("/giveaways/winner-claims");
  return response.data;
}

export async function confirmGiveawayPayout(draw_id: number, user_id: number, amount: string, unit: string) {
  const response = await api.post("/giveaways/confirm-payout", { draw_id, user_id, amount, unit });
  return response.data;
}


export async function getGiveawayNotificationSettings(): Promise<{guild_id:string|null;channel_id:string;enabled:boolean;message_template?:string}> {
  const response = await api.get("/giveaways/notification-settings");
  return response.data;
}
export async function setGiveawayNotificationSettings(channel_id: string, message_template?: string) {
  const response = await api.put("/giveaways/notification-settings", { channel_id, message_template });
  return response.data;
}

export async function overrideExpiredGiveawayClaim(draw_id:number, user_id:number, reason:string) {
  const response = await api.post("/giveaways/override-expired-claim", { draw_id, user_id, reason });
  return response.data;
}

export type GiveawayNotificationDelivery = {
  id: number;
  status: string;
  attempts: number;
  last_error: string | null;
  channel_id: string;
  content: string;
  created_at: string | null;
  delivered_at: string | null;
};
export async function getGiveawayNotificationDeliveries(): Promise<{deliveries: GiveawayNotificationDelivery[]}> {
  const response = await api.get("/giveaways/notification-deliveries");
  return response.data;
}
export async function retryGiveawayNotification(id: number) {
  const response = await api.post(`/giveaways/notification-deliveries/${id}/retry`);
  return response.data;
}

// Discord giveaway destination selector and delivery self-test.
export async function getGiveawayDiscordChannels(): Promise<{guild_id:string;channels:{id:string;name:string;category_id:string|null}[]}> {
  const response = await api.get("/giveaways/notification-channels");
  return response.data;
}
export async function queueGiveawayDiscordTest(): Promise<{success:boolean;delivery_id:number;status:string}> {
  const response = await api.post("/giveaways/notification-test");
  return response.data;
}


export async function clearOverviewActivity() {
  const response = await api.post("/dashboard/overview/activity/clear");
  return response.data;
}

export async function clearGiveawayDeliveryStatus() {
  const response = await api.post("/giveaways/notification-deliveries/clear");
  return response.data;
}


export type CustomChatCommand = {
  id: number; name: string; aliases: string[]; response: string; description: string;
  permission: "viewer" | "moderator" | "broadcaster";
  cooldown_seconds: number; enabled: boolean; timer_minutes: number; timer_seconds?: number;
};
export type CustomChatCommandInput = Omit<CustomChatCommand, "id">;
export async function getCustomChatCommands(): Promise<{commands:CustomChatCommand[]}> {
  return (await api.get("/dashboard/chat-commands")).data;
}
export async function saveCustomChatCommand(data:CustomChatCommandInput, id?:number) {
  return (await (id ? api.put(`/dashboard/chat-commands/${id}`, data) : api.post("/dashboard/chat-commands",data))).data;
}
export async function deleteCustomChatCommand(id:number) {
  return (await api.delete(`/dashboard/chat-commands/${id}`)).data;
}

// Read-only, authenticated audit log endpoints. Keep data scoped on the backend.
export type KcmsAuditLog = {
  id: number; streamer_id: number | null; action: string; target_type: string | null;
  target_id: string | null; actor_role: string | null; source: string | null;
  created_at: string | null;
};
export async function getAuditLogHistory(mode: "platform" | "streamer", streamerId?: number) {
  const endpoint = mode === "platform" ? "/platform/audit-logs" : "/dashboard/audit-logs";
  const response = await api.get<{success: boolean; audit_logs: KcmsAuditLog[]}>(endpoint, {
    params: mode === "streamer" ? {limit: 200, major_only: false} : streamerId ? {streamer_id: streamerId, limit: 200} : {limit: 200},
  });
  return response.data.audit_logs;
}


// Streamer Owner-only Team Management endpoints.
export type TeamAccount = {
  id: number;
  username: string;
  role: "owner" | "admin" | "moderator";
  tab_permissions: string[];
  is_active: boolean;
  created_at: string | null;
};

export async function listTeamAccounts(): Promise<{ success: boolean; accounts: TeamAccount[] }> {
  const response = await api.get("/dashboard/accounts");
  return response.data;
}

export async function createTeamAccount(payload: {
  username: string; password: string; role: "moderator";
}): Promise<{ success: boolean; account: TeamAccount }> {
  const response = await api.post("/dashboard/accounts", payload);
  return response.data;
}

export async function setTeamAccountActive(accountId: number, isActive: boolean) {
  const response = await api.patch(`/dashboard/accounts/${accountId}/status`, null, {
    params: { is_active: isActive },
  });
  return response.data;
}

export async function updateTeamPermissions(accountId: number, tabs: string[]) {
  const response = await api.put(`/dashboard/accounts/${accountId}/permissions`, { tabs });
  return response.data;
}

export async function resetTeamPassword(accountId: number, password: string) {
  const response = await api.post(`/dashboard/accounts/${accountId}/reset-password`, { password });
  return response.data;
}

export async function dismissExpiredGiveawayClaim(draw_id: number, user_id: number) {
  const response = await api.post("/giveaways/dismiss-expired-claim", {draw_id, user_id});
  return response.data;
}
