/** Dashboard URL vocabulary. Existing API tab grants remain the source of truth. */
export type LoginMode = "platform" | "streamer";
export type Page = "overview" | "streamers" | "owner-control" | "owner-services" | "owner-community" | "owner-staff" | "owner-security" | "owner-network" | "owner-intelligence" | "owner-database" | "owner-backups" | "owner-settings" | "audit-logs" | "community" | "giveaways" | "points-shop" | "slot-queue" | "settings" | "team" | "commands" | "bonus-hunts" | "predictions" | "tournaments" | "obs-overlays";
type Dimension = readonly [name: string, values: readonly string[]];
type Definition = {mode: LoginMode; page: Page; slug: string; dimensions: readonly Dimension[]; ownerOnly?: boolean};
const streamer = (page: Page, dimensions: readonly Dimension[] = [], ownerOnly = false): Definition => ({mode:"streamer",page,slug:page,dimensions,ownerOnly});
const platform = (page: Page, slug: string, dimensions: readonly Dimension[] = []): Definition => ({mode:"platform",page,slug,dimensions});
export const ROUTES: readonly Definition[] = [
  streamer("overview"), streamer("community"), streamer("giveaways", [["history",["live","history","archive","history-and-archive"]]]),
  streamer("points-shop"), streamer("slot-queue", [["queue",["pending","history"]]]),
  streamer("bonus-hunts", [["screen",["studio","history"]]]), streamer("predictions", [["category",["balance","highest-x"]]]),
  streamer("tournaments", [["screen",["studio","history"]]]), streamer("commands", [["commands",["builtins","custom","timers"]]]),
  streamer("settings", [["settings",["profile","kick","discord","notifications","backup"]]]), streamer("audit-logs"), streamer("team",[],true), streamer("obs-overlays",[],true),
  platform("overview","overview"), platform("owner-control","control-center",[["operation",["health","maintenance","announcements","services"]]]), platform("streamers","streamers"),
  platform("owner-services","streamer-controls",[["operation",["service","policy","live"]]]), platform("owner-community","community"), platform("owner-staff","staff-management"),
  platform("owner-security","security-center",[["security",["security","sessions","registration-security"]],["operation",["alerts","audit"]]]),
  platform("owner-network","network-intelligence",[["network",["connections","detections"]]]), platform("audit-logs","audit-logs"),
  platform("owner-intelligence","community-intelligence"), platform("owner-database","database-management",[["database",["overview","tables","maintenance","backups"]]]),
  platform("owner-backups","backup-recovery",[["operation",["backups"]]]), platform("owner-settings","settings",[["operation",["maintenance","announcements","giveaway-engine","kick-bot"]]]),
];
export type DashboardRoute = {definition: Definition; values: Record<string,string>};
export function routeMode(path: string): LoginMode | null {
  const match = /^\/(streamer|platform)(?:\/|$)/.exec(path);
  return match ? match[1] as LoginMode : null;
}
export function parseDashboardRoute(path: string): DashboardRoute | null {
  const segments = path.replace(/\/$/, "").split("/");
  if (segments[0] !== "" || segments.length < 3) return null;
  const definition = ROUTES.find(d=>d.mode===segments[1] && d.slug===segments[2]);
  if (!definition || segments.length > 3 + definition.dimensions.length) return null;
  const values: Record<string,string> = {};
  for (const [i,[key,choices]] of definition.dimensions.entries()) {
    const value = segments[i+3] ?? choices[0];
    if (!choices.includes(value)) return null;
    values[key] = value;
  }
  return {definition,values};
}
export function routePath(mode: LoginMode, page: Page, values: Record<string,string> = {}): string {
  const definition = ROUTES.find(d=>d.mode===mode && d.page===page);
  if (!definition) throw new Error("Unknown dashboard page");
  const parts = definition.dimensions.map(([key,choices])=>{
    const value = values[key] ?? choices[0];
    if (!choices.includes(value)) throw new Error("Unknown dashboard tab");
    return value;
  });
  return `/${mode}/${definition.slug}${parts.length?"/"+parts.join("/"):""}`;
}
export type RouteSession = {mode: LoginMode; data: any};
export function canAccessRoute(route: DashboardRoute | null, session: RouteSession | null): boolean {
  if (!route || !session || route.definition.mode!==session.mode) return false;
  if (session.mode==="platform") return session.data?.is_active===true && session.data?.id!=null;
  const account = session.data?.account;
  if (!account || !session.data?.streamer?.id || !["owner","admin","moderator"].includes(account.role)) return false;
  if (route.definition.ownerOnly) return account.role==="owner";
  return Array.isArray(account.tab_permissions) && account.tab_permissions.includes(route.definition.page) &&
    (route.definition.page!=="settings" || route.values.settings!=="backup" || account.role==="owner");
}
export function firstRoute(session: RouteSession): string {
  const order: Page[] = ["overview","community","giveaways","slot-queue","bonus-hunts","predictions","tournaments","points-shop","commands","settings","audit-logs","team","obs-overlays"];
  const definition = order.map(page=>ROUTES.find(d=>d.mode===session.mode&&d.page===page)).find(d=>d&&canAccessRoute({definition:d,values:{}},session));
  return definition ? routePath(session.mode,definition.page) : `/${session.mode}/unavailable`;
}
export function isWorkspaceLanding(path: string, mode: LoginMode): boolean {
  return path==="/" || path===`/${mode}` || path===`/${mode}/` || path===`/${mode}/login` || path===`/${mode}/login/`;
}

/** Prevent a new protected page or unapproved tab from rendering while session validation is pending. */
export function selectApprovedRoute(requestedPath: string, approvedPath: string | null, session: RouteSession | null): DashboardRoute | null {
  const requested = parseDashboardRoute(requestedPath), approved = parseDashboardRoute(approvedPath??"");
  if (!requested || !approved || requested.definition.page!==approved.definition.page || requested.definition.mode!==approved.definition.mode) return null;
  return canAccessRoute(requested,session) && canAccessRoute(approved,session) ? approved : null;
}

/** Legacy public catalog URLs served by the SPA hand off to the HTML API.
 * Only valid streamer slugs are accepted; never redirect to an external origin.
 */
export function publicShopDestination(pathname: string): string | null {
  const match = /^\/shop\/([a-z0-9][a-z0-9-]{0,99})\/?$/.exec(pathname);
  return match ? `/api/shop/${match[1]}` : null;
}

/** Dispatch only public pages, real workspace routes and generated root OBS URLs.
 * Authentication still belongs to App and the backend; this is not a permission grant.
 */
export function resolveSiteSurface(pathname: string, search: string, configuredSurface?: string): "public" | "dashboard" | "shop" | "not-found" {
  if (!pathname.startsWith("/") || pathname.includes("//")) return "not-found";
  const fixedSurface = configuredSurface === "platform" || configuredSurface === "streamer" ? configuredSurface : null;
  if (pathname === "/") {
    const query = new URLSearchParams(search);
    if (fixedSurface || query.has("kcms-overlay") || query.has("overlay")) return "dashboard";
    return "public";
  }
  if (publicShopDestination(pathname)) return "shop";
  const mode = routeMode(pathname);
  if (mode) {
    if (fixedSurface && mode !== fixedSurface) return "not-found";
    if (isWorkspaceLanding(pathname, mode) || parseDashboardRoute(pathname) ||
        pathname === `/${mode}/unavailable` || pathname === `/${mode}/unavailable/`) return "dashboard";
    return "not-found";
  }
  const publicPath = pathname.replace(/\/$/, "");
  if (!fixedSurface && ["/features", "/privacy", "/terms"].includes(publicPath)) return "public";
  return "not-found";
}
