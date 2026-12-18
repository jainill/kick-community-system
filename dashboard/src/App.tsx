import { useLocation, useNavigate } from "react-router-dom";
import { canAccessRoute, selectApprovedRoute, firstRoute, isWorkspaceLanding, parseDashboardRoute, routeMode, routePath, type LoginMode, type Page } from "./services/dashboardRoutes";
import { ApprovedPathContext } from "./services/useDashboardRoute";
import { ThemedSelect, ResponsiveTable } from "./components/UiControls";
import { prepareGiveawayReel, startVerifiedReel, REEL_DURATION_MS, REEL_HOLD_MS, type ReelResult } from "./components/giveawayReel";
import { uiConfirm, uiPrompt, uiAlert, uiStreamerDeletion } from "./components/UiDialog";

import { useEffect, useLayoutEffect, useRef, useState, lazy, Suspense, type FormEvent } from "react";
import ActiveNotificationMessage, { GIVEAWAY_DEFAULT } from "./components/ActiveNotificationMessage";
import { LayoutDashboard, UsersRound, Gift, Coins, ListOrdered, Dices, Trophy, Bot, Settings2, ScrollText, ShieldCheck, Network, Database, UserCog, SlidersHorizontal, RefreshCw, Pause, Play, Ban, RotateCcw, X } from "lucide-react";
import {
  api,
  platformLogin,
  streamerLogin,
  platformLogout,
  streamerLogout,
  getStreamers,
  createStreamer,
  updateStreamerStatus,
  getStreamerDetails,
  getStreamerAuditLogs,
  getDashboardOverview,
  clearOverviewActivity,
  clearGiveawayDeliveryStatus,
  getMembers,
  updateMember,
  getGiveawayHistory,
  getGiveawayPrizeHistory,
  type GiveawayPrize,
  getGiveawayWinnerClaims,
  getGiveawayNotificationSettings,
  getGiveawayDiscordChannels,
  queueGiveawayDiscordTest,
  getGiveawayNotificationDeliveries,
  retryGiveawayNotification,
  type GiveawayNotificationDelivery,
  setGiveawayNotificationSettings,
  confirmGiveawayPayout,
  overrideExpiredGiveawayClaim,
  dismissExpiredGiveawayClaim,
  type GiveawayClaim,
  getActiveGiveaway,
  getGiveawayEntries,
  removeGiveawayEntry,
  clearGiveawayEntries,
  deleteCompletedGiveaway,
  type GiveawayEntry,
  startGiveaway,
  drawGiveawayWinner,
  rerollGiveawayWinner,
  setGiveawayPaused,
  excludeGiveawayEntry,
  restoreGiveawayParticipant,
  type Giveaway,
  type Member,
  type DashboardOverview,
  type Streamer,
} from "./services/api";
import KickConnectionPanel from "./components/KickConnectionPanel";
import SlotCallNotificationSettings from "./components/SlotCallNotificationSettings";
import EconomyNotificationSettings from "./components/EconomyNotificationSettings";
import LiveKickChat from "./components/LiveKickChat";
import StreamerOnboarding from "./components/StreamerOnboarding";
import PlatformNotice from "./components/PlatformNotice";
import ConfigurationTransfer from "./components/ConfigurationTransfer";
import "./batch7.css";
import "./index.css";
import "./components/platform-control.css";
import "./noir-volt.css";
import "./ui-consistency.css";
import AnimatedValue from "./components/AnimatedValue";
import { isRoutineAudit } from "./components/auditPresentation";
import MessagePreview from "./components/MessagePreview";

const PointsShopPage = lazy(() => import("./components/PointsShopPage"));
const SlotQueuePage = lazy(() => import("./components/SlotQueuePage"));
const ChatCommandsPage = lazy(() => import("./components/ChatCommandsPage"));
const AuditLogsPage = lazy(() => import("./components/AuditLogsPage"));
const HuntsTournamentsPage = lazy(() => import("./components/HuntsTournamentsPage"));
const ObsStudio = lazy(() => import("./components/ObsOverlays"));
const ObsOutput = lazy(() => import("./components/ObsOverlays").then(m=>({default:m.ObsOutput})));
const StreamOverlay = lazy(() => import("./components/HuntsTournamentsPage").then(m=>({default:m.StreamOverlay})));
const TeamManagementPage = lazy(() => import("./components/TeamManagementPage"));
const HuntPredictionsPage = lazy(() => import("./components/HuntPredictionsPage"));
const PredictionChannelSettings = lazy(() => import("./components/HuntPredictionsPage").then(m=>({default:m.PredictionChannelSettings})));
const PlatformControl = lazy(() => import("./components/PlatformControl"));
const PlatformOperations = lazy(() => import("./components/PlatformOperations"));
const OwnerDatabase = lazy(() => import("./components/OwnerDatabase"));
const CommunityIntelligence = lazy(() => import("./components/OwnerDatabase").then(m=>({default:m.CommunityIntelligence})));
const ownerNav = [
  {page:"owner-control",label:"Control Center",icon:SlidersHorizontal},
  {page:"streamers",label:"Streamers",icon:UsersRound},
  {page:"owner-services",label:"Streamer controls",icon:Settings2},
  {page:"owner-community",label:"Community",icon:UsersRound},
  {page:"owner-staff",label:"Staff management",icon:UserCog},
  {page:"owner-security",label:"Security Center",icon:ShieldCheck},
  {page:"owner-network",label:"Network Intelligence",icon:Network},
  {page:"owner-intelligence",label:"Community Intelligence",icon:ShieldCheck},
  {page:"audit-logs",label:"Audit Logs",icon:ScrollText},
  {page:"owner-database",label:"Database Management",icon:Database},
  {page:"owner-backups",label:"Backup & Recovery",icon:Database},
  {page:"owner-settings",label:"Platform Settings",icon:Settings2},
] as const;

const surfaceValue=import.meta.env.VITE_KCMS_SURFACE;
const fixedSurface:LoginMode|null=surfaceValue==="platform"||surfaceValue==="streamer"?surfaceValue:null;
type Session = {
  mode: LoginMode;
  data: any;
};

function App() {
  const location=useLocation();
  if (fixedSurface!=="platform" && new URLSearchParams(location.search).has("kcms-overlay")) return <Suspense fallback={null}><ObsOutput /></Suspense>;
  if (fixedSurface!=="platform" && new URLSearchParams(location.search).has("overlay")) return <Suspense fallback={<p role="status">Loading overlay…</p>}><StreamOverlay /></Suspense>;
  return <DashboardApp />;
}

function sessionIdentity(value: Session | null): string {
  if (!value) return "";
  return value.mode==="platform"?`platform:${value.data?.id}`:`streamer:${value.data?.streamer?.id}:${value.data?.account?.id}`;
}

function DashboardApp() {
  const location=useLocation(), navigate=useNavigate();
  const [mode, setMode] = useState<LoginMode>(fixedSurface||routeMode(location.pathname)||"streamer");
  const [session, setSession] = useState<Session | null>(null);
  const [restoringSession, setRestoringSession] = useState(true);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [streamerSlug, setStreamerSlug] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [verifiedPath,setVerifiedPath]=useState<string | null>(null);
  const verifiedPathRef=useRef<string | null>(null);
  const authEpoch=useRef(0);
  const loggingOut=useRef(false);
  const lastPaths=useRef<Partial<Record<Page,string>>>({});
  const route=parseDashboardRoute(location.pathname);
  const allowed=canAccessRoute(route,session);
  const displayRoute=selectApprovedRoute(location.pathname,verifiedPath,session);
  const page: Page | "unavailable"=displayRoute?.definition.page??"unavailable";
  const checkingRoute=!!session && allowed && !displayRoute;
  const [routeError,setRouteError]=useState("");
  const identity=sessionIdentity(session);
  function approvePath(path:string|null){verifiedPathRef.current=path;setVerifiedPath(path);}
  function setPage(next:Page){
    if(!session||(allowed&&route?.definition.mode===session.mode&&route.definition.page===next))return;
    const remembered=(next==="settings"||next==="giveaways")?lastPaths.current[next]:undefined;
    const candidate=remembered&&canAccessRoute(parseDashboardRoute(remembered),session)?remembered:routePath(session.mode,next);
    if(candidate!==location.pathname || location.search || location.hash)void navigate(candidate);
  }
  function setRouteDimension(dimension:string,value:string){
    if(!route||!allowed||!(dimension in route.values))return;
    const path=routePath(route.definition.mode,route.definition.page,{...route.values,[dimension]:value});
    if(path!==location.pathname)void navigate({pathname:path,search:location.search,hash:location.hash});
  }
  const [showRoutineActivity,setShowRoutineActivity]=useState(false);
  const settingsSection=displayRoute?.values.settings??"profile";
  const setSettingsSection=(value:string)=>setRouteDimension("settings",value);
  useEffect(()=>{if(page==="settings"||page==="giveaways")lastPaths.current[page]=verifiedPath!;},[page,verifiedPath]);
  const [streamers, setStreamers] = useState<Streamer[]>([]);
  const [loadingStreamers, setLoadingStreamers] = useState(false);
  const [dashboardError, setDashboardError] = useState("");
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [savingStreamer, setSavingStreamer] = useState(false);

  const [selectedStreamer, setSelectedStreamer] = useState<any>(null);
  const [deletingStreamer, setDeletingStreamer] = useState(false);
  const streamerDeletionLock = useRef(false);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [detailLoading, setDetailLoading] = useState(false);
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(false);

  const [members, setMembers] = useState<Member[]>([]);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [memberSearch, setMemberSearch] = useState("");
  const [memberStatus, setMemberStatus] = useState("");
  const [editingMember, setEditingMember] = useState<Member | null>(null);
  const [savingMember, setSavingMember] = useState(false);
  const [giveaways, setGiveaways] = useState<Giveaway[]>([]);
  const [activeGiveaway, setActiveGiveaway] = useState<any>(null);
  const [giveawayKeyword, setGiveawayKeyword] = useState("");
  const [giveawayEntries, setGiveawayEntries] = useState<GiveawayEntry[]>([]);
  const [historyEntriesId, setHistoryEntriesId] = useState<number | null>(null);
  const [historyEntries, setHistoryEntries] = useState<GiveawayEntry[]>([]);
  const [giveawayActionBusy, setGiveawayActionBusy] = useState(false);
  const [prizeHistory,setPrizeHistory]=useState<GiveawayPrize[]>([]);
  const [prizeTotal,setPrizeTotal]=useState(0);
  const [prizeOffset,setPrizeOffset]=useState(0);
  const historyView=displayRoute?.values.history??"live";
  const archiveExpanded=historyView==="archive"||historyView==="history-and-archive";
  const historyExpanded=historyView==="history"||historyView==="history-and-archive";
  function updateHistory(history:boolean,archive:boolean){setRouteDimension("history",history?(archive?"history-and-archive":"history"):(archive?"archive":"live"));}
  const setArchiveExpanded=(next:(previous:boolean)=>boolean)=>updateHistory(historyExpanded,next(archiveExpanded));
  const setHistoryExpanded=(next:boolean)=>updateHistory(next,archiveExpanded);
  const keywordDirty=useRef(false);
  const pendingDraw=useRef<{id:number;reroll:boolean;key:string;previous:number}|null>(null);
  const [winnerClaims, setWinnerClaims] = useState<GiveawayClaim[]>([]);
  const [payoutAmounts, setPayoutAmounts] = useState<Record<string,string>>({});
  const [payoutUnits, setPayoutUnits] = useState<Record<string,string>>({});
  const drawLock = useRef(false);
  const activeRevealId = useRef<number | null>(null);
  const reelTrackRef = useRef<HTMLDivElement>(null);
  const sessionEpoch = useRef(0);
  const mainScrollRef = useRef<HTMLElement>(null);
  const [revealedGiveawayId,setRevealedGiveawayId]=useState<number|null>(null);
  const [drawSnapshot, setDrawSnapshot] = useState<{claimKeys:Set<string>;history:Giveaway[]} | null>(null);
  const [winnerReveal, setWinnerReveal] = useState<ReelResult | null>(null);
  const [revealedWinners, setRevealedWinners] = useState("");
  const visibleWinnerClaims = drawSnapshot ? winnerClaims.filter(c => drawSnapshot.claimKeys.has(`${c.draw_id}:${c.user_id}`)) : winnerClaims;
  const visibleGiveaways = drawSnapshot ? drawSnapshot.history : giveaways;
  const [giveawayDiscordChannel, setGiveawayDiscordChannel] = useState("");
  const [giveawayMessageTemplate,setGiveawayMessageTemplate] = useState("");
  const [savedGiveawayTemplate,setSavedGiveawayTemplate] = useState<string|null>(null);
  const [giveawayDiscordGuild, setGiveawayDiscordGuild] = useState<string|null>(null);
  const [giveawayDiscordChannels, setGiveawayDiscordChannels] = useState<{id:string;name:string}[]>([]);
  const [discordChannelLookupError, setDiscordChannelLookupError] = useState("");
  const [giveawayNotifications, setGiveawayNotifications] = useState<GiveawayNotificationDelivery[]>([]);
  const [countdownNow, setCountdownNow] = useState(Date.now());

  const refreshBusy = useRef(false);
  const giveawayLoadId = useRef(0);
  const [loadingGiveaways, setLoadingGiveaways] = useState(false);
  const [savingGiveaway, setSavingGiveaway] = useState(false);
  const [form, setForm] = useState({
    name: "",
    slug: "",
    owner_username: "",
    owner_password: "",
    kick_channel_id: "",
    discord_guild_id: "",
  });

  // An Overview response belongs only to the session/streamer that requested it.
  // Never display cached or late responses from another tenant.
  const overviewTenantRef = useRef<number | null>(null);

  async function loadDashboardOverview(expectedStreamerId: number) {
    setLoadingOverview(true);
    setDashboardError("");

    try {
      const data = await getDashboardOverview();
      if (overviewTenantRef.current !== expectedStreamerId) return;
      if (data.streamer.id !== expectedStreamerId) {
        setOverview(null);
        setDashboardError("Overview tenant mismatch. Please sign out and sign back in.");
        return;
      }
      setOverview(data);
    } catch (err: any) {
      if (overviewTenantRef.current === expectedStreamerId) {
        setOverview(null);
        setDashboardError(
          err.response?.data?.detail || "Could not load dashboard overview."
        );
      }
    } finally {
      if (overviewTenantRef.current === expectedStreamerId) setLoadingOverview(false);
    }
  }
  async function loadMembers() {
    const epoch=authEpoch.current;
    setLoadingMembers(true);
    setDashboardError("");

    try {
      const data = await getMembers({
        search: memberSearch || undefined,
        status: memberStatus || undefined,
      });
      if(epoch===authEpoch.current)setMembers(data.members || []);
    } catch (err: any) {
      if(epoch!==authEpoch.current)return;
      setDashboardError(
        err.response?.data?.detail || "Could not load community members."
      );
    } finally {
      if(epoch===authEpoch.current)setLoadingMembers(false);
    }
  }


  async function handleDeleteMember(member: Member) {
    if (!await uiConfirm(`Delete ${member.kick_username || "this member"}? Only this member's balance and pending slot requests will be removed. Historical records and all other members will be preserved. This Discord account can register again.`)) return;
    setSavingMember(true);
    setDashboardError("");
    try {
      await api.delete(`/users/${member.id}`, { params: { confirm: true } });
      setEditingMember(null);
      await loadMembers();
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not delete member.");
    } finally {
      setSavingMember(false);
    }
  }

  async function handleSaveMember() {
    if (!editingMember) return;

    setSavingMember(true);
    setDashboardError("");

    try {
      await updateMember(editingMember.id, {
        kick_username: editingMember.kick_username || undefined,
        rainbet_username: editingMember.rainbet_username || undefined,
        status: editingMember.status,
      });

      setEditingMember(null);
      await loadMembers();
    } catch (err: any) {
      setDashboardError(
        err.response?.data?.detail || "Could not update member."
      );
    } finally {
      setSavingMember(false);
    }
  }

  async function loadGiveaways() {
    const requestId = ++giveawayLoadId.current;
    setLoadingGiveaways(true);
    setDashboardError("");

    try {
      const [history, active, prizes] = await Promise.all([
        getGiveawayHistory(archiveExpanded),
        getActiveGiveaway(),
        getGiveawayPrizeHistory(prizeOffset),
      ]);
      const entries = active.active && active.giveaway
        ? await getGiveawayEntries(active.giveaway.id)
        : null;
      if (requestId !== giveawayLoadId.current) return;
      setGiveaways(history.giveaways || []);
      setPrizeHistory(prizes.records || []);setPrizeTotal(prizes.total || 0);
      if(!keywordDirty.current)setGiveawayKeyword(active.giveaway?.keyword || active.saved_keyword || history.giveaways?.[0]?.keyword || "");
      setActiveGiveaway(active.active ? active.giveaway : null);
      setGiveawayEntries(entries?.entries || []);
      const claims = await getGiveawayWinnerClaims();
      if (requestId === giveawayLoadId.current) setWinnerClaims(claims.claims || []);
    } catch (err: any) {
      if (requestId === giveawayLoadId.current) {
        setDashboardError(err.response?.data?.detail || "Could not load giveaways.");
      }
    } finally {
      if (requestId === giveawayLoadId.current) setLoadingGiveaways(false);
    }
  }

  async function refreshGiveawaysSilent() {
    if (refreshBusy.current) return;
    refreshBusy.current = true;
    const requestId = ++giveawayLoadId.current;
    try {
      const [history, active, prizes] = await Promise.all([
        getGiveawayHistory(archiveExpanded),
        getActiveGiveaway(),
        getGiveawayPrizeHistory(prizeOffset),
      ]);
      const entries = active.active && active.giveaway
        ? await getGiveawayEntries(active.giveaway.id)
        : null;
      if (requestId !== giveawayLoadId.current) return;
      setGiveaways(history.giveaways || []);
      setPrizeHistory(prizes.records || []);setPrizeTotal(prizes.total || 0);
      if(!keywordDirty.current)setGiveawayKeyword(active.giveaway?.keyword || active.saved_keyword || history.giveaways?.[0]?.keyword || "");
      setActiveGiveaway(active.active ? active.giveaway : null);
      setGiveawayEntries(entries?.entries || []);
      const claims = await getGiveawayWinnerClaims();
      if (requestId === giveawayLoadId.current) setWinnerClaims(claims.claims || []);
    } catch (err) {
      console.error("Giveaway live refresh failed", err);
    } finally {
      refreshBusy.current = false;
      if (requestId === giveawayLoadId.current) setLoadingGiveaways(false);
    }
  }


  async function handleRemoveGiveawayEntry(giveawayId: number, entry: GiveawayEntry) {
    if (!await uiConfirm(`Remove ${entry.kick_username} from this giveaway? They can re-enter while entries remain open.`)) return;
    setGiveawayActionBusy(true);
    try {
      await removeGiveawayEntry(giveawayId, entry.id);
      await loadGiveaways();
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not remove participant.");
    } finally {
      setGiveawayActionBusy(false);
    }
  }

  async function handleClearGiveawayEntries(giveawayId: number) {
    if (drawLock.current || !await uiConfirm("Clear the current participant queue? The keyword, previous draws and prize records will be retained.")) return;
    setGiveawayActionBusy(true);
    try {
      await clearGiveawayEntries(giveawayId);
      setRevealedWinners("");setRevealedGiveawayId(null);
      await loadGiveaways();
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not clear giveaway entries.");
    } finally {
      setGiveawayActionBusy(false);
    }
  }

  async function handleDeleteCompletedGiveaway(giveaway: Giveaway) {
    if (giveaway.is_active) return;
    if (!await uiConfirm(`Remove completed giveaway "${giveaway.keyword}" from dashboard history? Its winner, payout, and audit records will be retained.`)) return;
    setGiveawayActionBusy(true);
    try {
      await deleteCompletedGiveaway(giveaway.id);
      if (historyEntriesId === giveaway.id) {
        setHistoryEntriesId(null);
        setHistoryEntries([]);
      }
      await loadGiveaways();
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || `Could not remove giveaway from history (HTTP ${err.response?.status || "unknown"}). Check backend logs.`);
    } finally {
      setGiveawayActionBusy(false);
    }
  }

  async function toggleHistoryEntries(giveawayId: number) {
    if (historyEntriesId === giveawayId) {
      setHistoryEntriesId(null);
      setHistoryEntries([]);
      return;
    }
    try {
      const result = await getGiveawayEntries(giveawayId);
      setHistoryEntries(result.entries || []);
      setHistoryEntriesId(giveawayId);
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not load historical participants.");
    }
  }

  async function handleStartGiveaway() {
    if (!giveawayKeyword.trim() || drawLock.current || pendingDraw.current) return;

    setSavingGiveaway(true);
    setDashboardError("");

    try {
      await startGiveaway(giveawayKeyword.trim());
      setRevealedWinners("");setRevealedGiveawayId(null);
      keywordDirty.current=false;
      await loadGiveaways();
    } catch (err: any) {
      setDashboardError(
        err.response?.data?.detail || "Could not save giveaway keyword."
      );
    } finally {
      setSavingGiveaway(false);
    }
  }

  async function handleToggleGiveawayPaused(id: number, paused: boolean) {
    setGiveawayActionBusy(true);
    try {
      await setGiveawayPaused(id, paused);
      await loadGiveaways();
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not update giveaway entry status.");
    } finally { setGiveawayActionBusy(false); }
  }

  async function handleExcludeEntry(id: number, entry: GiveawayEntry) {
    if (!await uiConfirm(`Exclude ${entry.kick_username} from this giveaway?`)) return;
    setGiveawayActionBusy(true);
    try {
      await excludeGiveawayEntry(id, entry.id);
      await loadGiveaways();
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not exclude participant.");
    } finally { setGiveawayActionBusy(false); }
  }

  async function handleRestoreEntry(id: number, entry: GiveawayEntry) {
    if (!entry.user_id) return;
    setGiveawayActionBusy(true);
    try {
      await restoreGiveawayParticipant(id, entry.user_id);
      await loadGiveaways();
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not restore participant.");
    } finally { setGiveawayActionBusy(false); }
  }

  useEffect(() => {
    if (session?.mode !== "streamer" || page !== "giveaways") return;
    const timer = window.setInterval(() => {
      const now = Date.now();
      setCountdownNow(now);

    }, 250);
    return () => window.clearInterval(timer);
  }, [session, page]);

  function finishGiveawayReveal(reveal: ReelResult) {
    if (activeRevealId.current !== reveal.drawId) return;
    activeRevealId.current = null;
    setRevealedWinners(reveal.label);
    setRevealedGiveawayId(reveal.giveawayId);
    setWinnerReveal(null);
    setDrawSnapshot(null);
    drawLock.current = false;
  }

  useLayoutEffect(() => {
    if (!winnerReveal) return;
    const reveal = winnerReveal;
    if (page === "giveaways" && reelTrackRef.current) {
      // Do not reveal from an unrelated timer or an old CSS animationend event.
      // The actual landing row is centered and held before revealing the result.
      return startVerifiedReel(reelTrackRef.current, () => finishGiveawayReveal(reveal));
    }
    // No on-screen reel (navigation away): finish the recorded result without a fake animation.
    const timer = window.setTimeout(() => finishGiveawayReveal(reveal), REEL_DURATION_MS + REEL_HOLD_MS);
    return () => window.clearTimeout(timer);
  }, [winnerReveal, page]);

  async function handleOverrideExpiredClaim(claim: GiveawayClaim) {
    const reason = await uiPrompt(`Winner ${claim.kick_username} did not reply within 30 seconds. Enter a reason to approve manually, or cancel to keep the claim expired.`, "Streamer manually approved expired winner");
    if (!reason || reason.trim().length < 5) return;
    if (!await uiConfirm("Approve this EXPIRED claim without a Kick chat response? This is recorded in the audit log.")) return;
    setGiveawayActionBusy(true);
    try {
      await overrideExpiredGiveawayClaim(claim.draw_id, claim.user_id, reason.trim());
      await loadGiveaways();
    } catch (err:any) {
      setDashboardError(err.response?.data?.detail || "Could not manually approve claim.");
    } finally { setGiveawayActionBusy(false); }
  }

  async function handleDismissExpiredClaim(claim: GiveawayClaim) {
    if (giveawayActionBusy) return;
    if (!await uiConfirm(`Dismiss ${claim.kick_username}'s expired claim without a payout? The draw record will be retained.`)) return;
    setGiveawayActionBusy(true);
    try {
      await dismissExpiredGiveawayClaim(claim.draw_id, claim.user_id);
      setWinnerClaims(old => old.filter(c => c.draw_id !== claim.draw_id || c.user_id !== claim.user_id));
      await loadGiveaways();
      setDashboardError("");
    } catch (err:any) {
      setDashboardError(err.response?.data?.detail || "Could not dismiss expired claim.");
    } finally { setGiveawayActionBusy(false); }
  }

  async function handleConfirmPayout(claim: GiveawayClaim) {
    const id = `${claim.draw_id}:${claim.user_id}`;
    const amount = payoutAmounts[id]?.trim() || "";
    const unit = (payoutUnits[id] || "INR").trim();
    if (!amount || !Number.isFinite(Number(amount)) || Number(amount) <= 0) {
      setDashboardError("Enter a positive prize amount."); return;
    }
    if (!await uiConfirm(`Record payout of ${amount} ${unit} for ${claim.kick_username}?`)) return;
    setGiveawayActionBusy(true);
    try {
      const result = await confirmGiveawayPayout(claim.draw_id, claim.user_id, amount, unit);
      await loadGiveaways();
      if (result.claim.notification === "not_configured") {
        setDashboardError("Payout recorded, but Discord winner notifications are not configured. Configure a giveaway_winner notification channel.");
      } else {
        setDashboardError("");
      }
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not confirm giveaway payout.");
    } finally { setGiveawayActionBusy(false); }
  }

  async function runGiveawayDraw(id:number, reroll:boolean) {
    if(drawLock.current || giveawayActionBusy || winnerReveal) return;
    drawLock.current = true;
    const epoch=sessionEpoch.current;
    let revealStarted=false;
    try {
      const question=reroll?"Reroll one winner? Previous winners may be selected again.":"Draw one winner? Previous winners may be selected again.";
      if(!await uiConfirm(question) || epoch!==sessionEpoch.current) return;
      setGiveawayActionBusy(true);
      setRevealedWinners("");
      setRevealedGiveawayId(null);
      const count = 1;
      if(pendingDraw.current && (pendingDraw.current.id!==id || pendingDraw.current.reroll!==reroll)) {
        setDashboardError("Resolve the previous uncertain draw by retrying it before starting another.");return;
      }
      const requestKey=pendingDraw.current?.key || (typeof crypto.randomUUID==="function"?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint8Array(24)),v=>v.toString(16).padStart(2,"0")).join(""));
      const previous=pendingDraw.current?.previous ?? (activeGiveaway?.id===id ? activeGiveaway.latest_draw_id : giveaways.find(g=>g.id===id)?.latest_draw_id) ?? 0;
      pendingDraw.current={id,reroll,key:requestKey,previous};
      const entrants = (activeGiveaway?.id === id ? giveawayEntries : historyEntriesId === id ? historyEntries : [])
        .filter(entry => !entry.excluded && entry.user_id != null).map(entry => entry.kick_username);
      setDrawSnapshot({claimKeys:new Set(winnerClaims.map(c=>`${c.draw_id}:${c.user_id}`)),history:giveaways});
      const result=await (reroll?rerollGiveawayWinner(id,count,requestKey,previous):drawGiveawayWinner(id,count,requestKey,previous));
      if(epoch!==sessionEpoch.current)return;
      const reveal = prepareGiveawayReel(result.result, id, count, entrants);
      pendingDraw.current=null;
      activeRevealId.current = reveal.drawId;
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        finishGiveawayReveal(reveal);
      } else {
        setWinnerReveal(reveal);
      }
      revealStarted=true;
      await loadGiveaways();
    } catch(err:any) {
      if(epoch===sessionEpoch.current && [400,401,403,404,409,422].includes(err.response?.status))pendingDraw.current=null;
      if(epoch===sessionEpoch.current)setDashboardError(err.response?.data?.detail || (err instanceof Error && err.message.startsWith("The server draw result") ? err.message : "Draw request failed. Check giveaway history before trying again; the server may have recorded the draw."));
    } finally {
      if(epoch===sessionEpoch.current){setGiveawayActionBusy(false);
      if(!revealStarted){setDrawSnapshot(null);drawLock.current=false;}}
    }
  }
  async function handleRerollGiveaway(id:number){await runGiveawayDraw(id,true);}
  async function handleDrawGiveaway(id:number){await runGiveawayDraw(id,false);}
  useEffect(()=>{const el=mainScrollRef.current;if(!el)return;el.scrollTop=0;const target=el.querySelector(".welcome")||el.querySelector(".topbar");if(target && !window.matchMedia("(prefers-reduced-motion: reduce)").matches)target.animate([{opacity:.75},{opacity:1}],{duration:400,easing:"cubic-bezier(.22,1,.36,1)"});},[page,session?.mode]);
  // Store only the selected account type, never credentials or session tokens.
  function rememberMode(value: LoginMode | null) {
    try {
      if (value) localStorage.setItem("kcms.loginMode", value);
      else localStorage.removeItem("kcms.loginMode");
    } catch { /* Cookie authentication remains authoritative. */ }
  }
  function resetGiveawayView(){
    sessionEpoch.current++; giveawayLoadId.current++; drawLock.current=false; activeRevealId.current=null;
    setGiveawayActionBusy(false);setDrawSnapshot(null);setWinnerReveal(null);setRevealedWinners("");setRevealedGiveawayId(null);
    keywordDirty.current=false;pendingDraw.current=null;setGiveawayKeyword("");setPrizeHistory([]);setPrizeTotal(0);setPrizeOffset(0);
    setGiveaways([]);setActiveGiveaway(null);setGiveawayEntries([]);setWinnerClaims([]);setHistoryEntries([]);setHistoryEntriesId(null);setPayoutAmounts({});setPayoutUnits({});
  }
  function activateSession(selectedMode: LoginMode, data: any) {
    if(fixedSurface && selectedMode!==fixedSurface)throw new Error("Incorrect workspace.");
    resetGiveawayView();
    overviewTenantRef.current = selectedMode === "streamer" ? data.streamer.id : null;
    setOverview(null);
    setLoadingOverview(selectedMode === "streamer");
    setDashboardError("");
    setMode(selectedMode);
    setUsername(data.account?.username || data.username || "");
    setStreamerSlug(data.streamer?.slug || "");
    setSession({ mode: selectedMode, data });
    authEpoch.current++;
    lastPaths.current={};
    setRouteError("");
    const authenticated={mode:selectedMode,data};
    const requested=window.location.pathname;
    const destination=isWorkspaceLanding(requested,selectedMode)?firstRoute(authenticated):requested;
    approvePath(canAccessRoute(parseDashboardRoute(destination),authenticated)?destination:null);
    if(destination!==requested)void navigate({pathname:destination,search:window.location.search},{replace:true});
    rememberMode(selectedMode);
  }
  useEffect(() => {
    let cancelled = false;
    const controller=new AbortController();
    async function restore() {
      let saved: string | null = null;
      try { saved = localStorage.getItem("kcms.loginMode"); } catch { /* unavailable */ }
      try {
        const requested=fixedSurface||routeMode(window.location.pathname)||(saved==="platform"||saved==="streamer"?saved:null);
        if (!requested) return;
        const response = await api.get(requested === "platform" ? "/platform/auth/me" : "/auth/me",{signal:controller.signal,timeout:15000});
        if (!cancelled) activateSession(requested, response.data);
      } catch (err: any) {
        if (!cancelled) {
          if ([401, 403].includes(err.response?.status)) rememberMode(null);
          else setError("Could not restore your session. Sign in or refresh to retry.");
        }
      } finally { if (!cancelled) setRestoringSession(false); }
    }
    void restore();
    return () => { cancelled = true; controller.abort(); };
  }, []);

  useEffect(()=>{if(!session&&!fixedSurface){const requested=routeMode(location.pathname);if(requested)setMode(requested);}},[session,location.pathname]);
  useEffect(()=>{if(session&&isWorkspaceLanding(location.pathname,session.mode))void navigate(firstRoute(session),{replace:true});},[session,location.pathname]);

  // Validate the selected workspace on navigation and focus. The previous approved
  // tab remains mounted while checking another tab of the same permitted page.
  // New pages never render or start their data effects until this check succeeds.
  useEffect(()=>{
    if(!session)return;
    const path=location.pathname;
    setRouteError("");
    if(!route || route.definition.mode!==session.mode)return;
    const epoch=authEpoch.current;
    let live=true, pending=false;
    let controller:AbortController|undefined;
    const refresh=async()=>{
      if(!live||pending||loggingOut.current||document.hidden)return;
      pending=true;controller=new AbortController();
      try{
        const response=await api.get(session.mode==="platform"?"/platform/auth/me":"/auth/me",{signal:controller.signal,timeout:15000});
        if(!live||epoch!==authEpoch.current||loggingOut.current)return;
        const updated:Session={mode:session.mode,data:response.data};
        if(sessionIdentity(updated)!==identity){clearSession();setError("Your session changed. Please sign in again.");return;}
        setSession(previous=>previous&&JSON.stringify(previous.data)===JSON.stringify(updated.data)?previous:updated);
        setRouteError("");
        approvePath(canAccessRoute(parseDashboardRoute(path),updated)?path:null);
      }catch(err:any){
        if(!live||epoch!==authEpoch.current||loggingOut.current)return;
        approvePath(null);
        if([401,403].includes(err.response?.status)){clearSession();setError("Your session is no longer available. Please sign in again.");}
        else setRouteError("Could not verify dashboard access. Refresh or return to this tab to retry.");
      }finally{pending=false;}
    };
    if(verifiedPathRef.current!==path)void refresh();
    const onVisible=()=>{if(!document.hidden)void refresh();};
    window.addEventListener("focus",onVisible);document.addEventListener("visibilitychange",onVisible);
    const timer=window.setInterval(onVisible,60000);
    return()=>{live=false;controller?.abort();window.clearInterval(timer);window.removeEventListener("focus",onVisible);document.removeEventListener("visibilitychange",onVisible);};
  },[identity,location.pathname]);

  async function handleLogin(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");

    try {
      const data =
        (fixedSurface || mode) === "platform"
          ? await platformLogin(username, password)
          : await streamerLogin(streamerSlug, username, password);

      activateSession(fixedSurface || mode, data);
      setPassword("");
    } catch (err: any) {
      setError(
        err.response?.data?.detail ||
          "Login failed. Check your credentials and backend connection."
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleLogout() {
    loggingOut.current=true;
    try {
      if (session?.mode === "platform") {
        await platformLogout();
      } else {
        await streamerLogout();
      }
    } catch {
      loggingOut.current=false;
      setDashboardError("Logout request failed. Please retry.");
      await uiAlert("Logout failed. Please retry before leaving this device.");
      return;
    }
    const loginMode=session?.mode??mode;
    clearSession();
    loggingOut.current=false;
    void navigate(`/${loginMode}/login`,{replace:true});
  }

  function clearSession(){
    authEpoch.current++;
    approvePath(null);
    lastPaths.current={};
    rememberMode(null);
    resetGiveawayView();
    overviewTenantRef.current = null;
    setOverview(null);
    setLoadingOverview(false);
    setSession(null);
    setUsername("");
    setPassword("");
    setStreamerSlug("");
    setStreamers([]);
    setSelectedStreamer(null);
    setMembers([]);
    setAuditLogs([]);
    setEditingMember(null);
    setDashboardError("");
  }

  async function loadStreamers() {
    const epoch=authEpoch.current;
    setLoadingStreamers(true);
    setDashboardError("");

    try {
      const data = await getStreamers();
      if(epoch===authEpoch.current)setStreamers(data.streamers || []);
    } catch (err: any) {
      if(epoch!==authEpoch.current)return;
      setDashboardError(
        err.response?.data?.detail ||
          "Could not load streamer accounts."
      );
    } finally {
      if(epoch===authEpoch.current)setLoadingStreamers(false);
    }
  }

  useEffect(() => {
    if (session?.mode === "platform") {
      loadStreamers();
    }
  }, [session]);
  useEffect(() => {
    if (session?.mode === "streamer" &&
        session.data?.account?.tab_permissions?.includes("overview")) {
      void loadDashboardOverview(session.data.streamer.id);
    }
  }, [session]);

  useEffect(() => {
    if (session?.mode === "streamer" && page === "community") {
      loadMembers();
    }
  }, [session, page]);

  useEffect(() => {
    if (session?.mode === "streamer" && page === "giveaways") {
      void loadGiveaways();
    }
  }, [session, page, prizeOffset, historyExpanded, archiveExpanded]);

  useEffect(() => {
    if (session?.mode !== "streamer" || page !== "settings") return;
    let live=true;
    setSavedGiveawayTemplate(null);
    void getGiveawayNotificationSettings().then((v) => {
      if(!live)return;
      setGiveawayDiscordChannel(v.channel_id || "");
      setGiveawayMessageTemplate(v.message_template || "");
      setSavedGiveawayTemplate(v.message_template || "");
      setGiveawayDiscordGuild(v.guild_id || null);
    }).catch((err:any) => {if(live)setDashboardError(err.response?.data?.detail || "Could not load Discord notification settings.");});
    void getGiveawayDiscordChannels().then((data) => {
      if(!live)return;
      setGiveawayDiscordChannels(data.channels || []);
      setDiscordChannelLookupError("");
    }).catch((err:any) => {
      if(live)setDiscordChannelLookupError(err.response?.data?.detail || "Could not load channels. Verify the Discord bot belongs to this server.");
    });
    let busy = false;
    const refresh = async () => {
      if (!live || busy || document.hidden) return;
      busy = true;
      try { const data=await getGiveawayNotificationDeliveries();if(live)setGiveawayNotifications(data.deliveries || []); }
      catch (err:any) { if(live)setDashboardError(err.response?.data?.detail || "Could not load Discord delivery status."); }
      finally { busy = false; }
    };
    void refresh();
    const timer = window.setInterval(() => { void refresh(); }, 2000);
    return () => {live=false;window.clearInterval(timer);};
  }, [session, page]);

  async function handleClearOverviewActivity() {
    if (!await uiConfirm("Clear visible activity in Overview? The audit log is preserved.")) return;
    try {
      await clearOverviewActivity();
      setOverview(await getDashboardOverview());
      setDashboardError("");
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not clear overview activity.");
    }
  }

  async function handleClearGiveawayDeliveryStatus() {
    if (!await uiConfirm("Clear visible Discord giveaway delivery status? Pending messages will still be delivered.")) return;
    try {
      await clearGiveawayDeliveryStatus();
      setGiveawayNotifications((await getGiveawayNotificationDeliveries()).deliveries || []);
      setDashboardError("");
    } catch (err: any) {
      setDashboardError(err.response?.data?.detail || "Could not clear Discord delivery status.");
    }
  }

  async function handleRetryGiveawayNotification(id: number) {
    if (!await uiConfirm("Retry this failed Discord notification? Ensure the bot has channel permissions first.")) return;
    try {
      await retryGiveawayNotification(id);
      setGiveawayNotifications((await getGiveawayNotificationDeliveries()).deliveries || []);
    } catch (err:any) {
      setDashboardError(err.response?.data?.detail || "Retry failed.");
    }
  }

  async function handleTestGiveawayDiscord() {
    try {
      const result = await queueGiveawayDiscordTest();
      setDashboardError("");
      await uiAlert(`Test queued (#${result.delivery_id}). Check Delivery Status after the bot processes it.`);
      setGiveawayNotifications((await getGiveawayNotificationDeliveries()).deliveries || []);
    } catch (err:any) {
      setDashboardError(err.response?.data?.detail || "Discord test could not be queued.");
    }
  }

  async function handleSaveGiveawayDiscordChannel() {
    if (!/^\d{15,25}$/.test(giveawayDiscordChannel.trim())) {
      setDashboardError("Enter a valid Discord channel ID (enable Discord Developer Mode to copy it)."); return;
    }
    try {
      await setGiveawayNotificationSettings(giveawayDiscordChannel.trim(), giveawayMessageTemplate);
      setSavedGiveawayTemplate(giveawayMessageTemplate.trim());
      setDashboardError("");
      await uiAlert("Giveaway notification channel saved.");
    } catch (err:any) {
      const detail = err.response?.data?.detail;
      setDashboardError(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((item:any)=>String(item?.msg || "Invalid input")).join("; ") : "Unable to configure Discord winner announcements.");
    }
  }

  // Refresh only the visible dashboard section, and pause in hidden tabs.
  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    let pending = false;
    const poll = async () => {
      if (cancelled || pending || document.visibilityState !== "visible") return;
      pending = true;
      try {
        if (session.mode === "streamer") {
          if (page === "giveaways") await refreshGiveawaysSilent();
          else if (page === "overview") {
            const data = await getDashboardOverview();
            const expectedStreamerId = session.data.streamer.id;
            if (!cancelled && overviewTenantRef.current === expectedStreamerId) {
              if (data.streamer.id === expectedStreamerId) setOverview(data);
              else {
                setOverview(null);
                setDashboardError("Overview tenant mismatch. Please sign out and sign back in.");
              }
            }
          } else if (page === "community" && !editingMember) {
            const data = await getMembers({
              search: memberSearch || undefined,
              status: memberStatus || undefined,
            });
            if (!cancelled) setMembers(data.members || []);
          }
        } else if (page === "streamers" || page === "overview") {
          const data = await getStreamers();
          if (!cancelled) setStreamers(data.streamers || []);
        }
      } catch (err) {
        console.error("Live dashboard refresh failed", err);
      } finally {
        pending = false;
      }
    };
    const interval = window.setInterval(() => { void poll(); }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(interval);
    };
  }, [session, page, editingMember, memberSearch, memberStatus, prizeOffset, archiveExpanded]);

  async function handleCreateStreamer(event: FormEvent) {
    event.preventDefault();
    setSavingStreamer(true);
    setDashboardError("");

    try {
      const payload = {
        name: form.name.trim(),
        slug: form.slug.trim().toLowerCase(),
        owner_username: form.owner_username.trim().toLowerCase(),
        owner_password: form.owner_password,
        kick_channel_id: form.kick_channel_id.trim() || undefined,
        discord_guild_id: form.discord_guild_id.trim() || undefined,
      };

      const result = await createStreamer(payload);

      setForm({
        name: "",
        slug: "",
        owner_username: "",
        owner_password: "",
        kick_channel_id: "",
        discord_guild_id: "",
      });

      setShowCreateForm(false);
      await loadStreamers();

      await uiAlert(
        `Streamer created successfully!\nStreamer: ${result.streamer.name}\nOwner username: ${result.owner.username}`
      );
    } catch (err: any) {
      setDashboardError(
        err.response?.data?.detail ||
          "Could not create streamer."
      );
    } finally {
      setSavingStreamer(false);
    }
  }

  async function handleDeleteStreamer(streamer: Streamer) {
    if (streamer.is_active || streamerDeletionLock.current) return;
    const epoch = authEpoch.current;
    streamerDeletionLock.current = true;
    setDeletingStreamer(true);
    setDashboardError("");
    try {
      const {data: preview} = await api.get(`/platform/streamers/${streamer.id}/deletion-preview`);
      if (epoch !== authEpoch.current) return;
      const credentials = await uiStreamerDeletion(streamer.name, preview.slug, preview.counts, preview.total);
      if (!credentials || epoch !== authEpoch.current) return;
      try {
        await api.post(`/platform/streamers/${streamer.id}/delete`, {...credentials, counts: preview.counts});
      } finally {
        credentials.password = "";
      }
      if (epoch !== authEpoch.current) return;
      setSelectedStreamer((current: any) => current?.streamer?.id === streamer.id ? null : current);
      if (selectedStreamer?.streamer?.id === streamer.id) setAuditLogs([]);
      await loadStreamers();
    } catch (err: any) {
      if (epoch !== authEpoch.current) return;
      const detail = err.response?.data?.detail;
      setDashboardError(typeof detail === "string" ? detail : "Could not delete streamer. Refresh the list to verify its status.");
    } finally {
      streamerDeletionLock.current = false;
      setDeletingStreamer(false);
    }
  }

  async function handleStatusChange(streamer: Streamer) {
    const action = streamer.is_active ? "suspend" : "activate";

    const confirmed = await uiConfirm(
      `Are you sure you want to ${action} ${streamer.name}?`
    );

    if (!confirmed) return;

    setDashboardError("");

    try {
      await updateStreamerStatus(
        streamer.id,
        !streamer.is_active
      );

      await loadStreamers();

      if (selectedStreamer?.streamer?.id === streamer.id) {
        await openStreamerDetails(streamer.id);
      }
    } catch (err: any) {
      setDashboardError(
        err.response?.data?.detail ||
          "Could not update streamer status."
      );
    }
  }

  async function openStreamerDetails(id: number) {
    const epoch=authEpoch.current;
    setDetailLoading(true);
    setDashboardError("");

    try {
      const [details, logs] = await Promise.all([
        getStreamerDetails(id),
        getStreamerAuditLogs(id),
      ]);

      if(epoch!==authEpoch.current)return;
      setSelectedStreamer(details);
      setAuditLogs(logs.audit_logs || []);
    } catch (err: any) {
      if(epoch!==authEpoch.current)return;
      setDashboardError(
        err.response?.data?.detail ||
          "Could not load streamer details."
      );
    } finally {
      if(epoch===authEpoch.current)setDetailLoading(false);
    }
  }

  // Never render a stale protected section after account changes.
  // API checks remain authoritative; this is only navigation hygiene.
  const staffCan = (tab: string) => session?.mode === "streamer" &&
    (session.data?.account?.tab_permissions || []).includes(tab);

  if (restoringSession) return <div className="content-card" role="status">Checking your session...</div>;

  if (session) {
    const platform = session.mode === "platform";
    const visibleOverview = session.mode === "streamer" &&
      overview?.streamer.id === session.data?.streamer?.id ? overview : null;

    const overviewActivity=(visibleOverview?.recent_activity??[]).filter(event=>showRoutineActivity||!isRoutineAudit(event.action));
    const activeCount = streamers.filter(
      (streamer) => streamer.is_active
    ).length;

    const suspendedCount = streamers.length - activeCount;

    return (
      <ApprovedPathContext.Provider value={verifiedPath}>
      <main className="dashboard">
        <aside className="sidebar kcms-sidebar-v2">
          <div className="brand streamvolt-brand"><img className="streamvolt-wordmark" src="/streamvolt-logo.png" alt="StreamVolt"/><img className="streamvolt-mark" src="/streamvolt-icon.png" alt="" aria-hidden="true"/></div>
          <div className="sidebar-label">WORKSPACE</div>
          {(platform || staffCan("overview")) && <button className={`nav-item ${page === "overview" ? "active" : ""}`} onClick={() => {setPage("overview");setSelectedStreamer(null);}}><LayoutDashboard size={18} aria-hidden="true"/> Overview</button>}
          {platform ? (
            <>{ownerNav.map((item,i)=><div key={item.page} className="nv-nav-group-item">{i===3&&<div className="sidebar-label">MANAGEMENT</div>}{i===5&&<div className="sidebar-label">SECURITY &amp; MONITORING</div>}{i===9&&<div className="sidebar-label">SYSTEM</div>}<button className={`nav-item ${page===item.page?"active":""}`} aria-current={page===item.page?"page":undefined} aria-label={item.label} title={item.label} onClick={()=>{setPage(item.page);setSelectedStreamer(null);}}><item.icon size={18} aria-hidden="true"/>{item.label}</button></div>)}</>
          ) : <>
            {staffCan("community") && <button className={`nav-item ${page === "community" ? "active" : ""}`} onClick={() => setPage("community")}><UsersRound size={18} aria-hidden="true"/> Community</button>}
            {staffCan("giveaways") && <button className={`nav-item ${page === "giveaways" ? "active" : ""}`} onClick={() => setPage("giveaways")}><Gift size={18} aria-hidden="true"/> Giveaways</button>}
            {staffCan("points-shop") && <button className={`nav-item ${page === "points-shop" ? "active" : ""}`} onClick={() => setPage("points-shop")}><Coins size={18} aria-hidden="true"/> Points &amp; Shop</button>}
            {staffCan("slot-queue") && <button className={`nav-item ${page === "slot-queue" ? "active" : ""}`} onClick={() => setPage("slot-queue")}><ListOrdered size={18} aria-hidden="true"/> Slot Queue</button>}
            {staffCan("bonus-hunts") && <button className={`nav-item ${page === "bonus-hunts" ? "active" : ""}`} onClick={() => setPage("bonus-hunts")}><Dices size={18} aria-hidden="true"/> Bonus Hunts</button>}
            {staffCan("predictions") && <button className={`nav-item ${page === "predictions" ? "active" : ""}`} onClick={() => setPage("predictions")}><Trophy size={18} aria-hidden="true"/> Discord Predictions</button>}
            {staffCan("tournaments") && <button className={`nav-item ${page === "tournaments" ? "active" : ""}`} onClick={() => setPage("tournaments")}><Trophy size={18} aria-hidden="true"/> Tournaments</button>}
            {staffCan("commands") && <button className={`nav-item ${page === "commands" ? "active" : ""}`} onClick={() => setPage("commands")}><Bot size={18} aria-hidden="true"/> Commands &amp; Timers</button>}
            {session.data?.account?.role === "owner" && <button className={`nav-item ${page === "team" ? "active" : ""}`} onClick={() => setPage("team")}><ShieldCheck size={18} aria-hidden="true"/> Team Management</button>}
            {session.data?.account?.role === "owner" && <button className={`nav-item ${page === "obs-overlays" ? "active" : ""}`} onClick={() => setPage("obs-overlays")}><LayoutDashboard size={18} aria-hidden="true"/> OBS Overlays</button>}
            {staffCan("settings") && <button className={`nav-item ${page === "settings" ? "active" : ""}`} onClick={() => setPage("settings")}><Settings2 size={18} aria-hidden="true"/> Settings</button>}
          </>}
          {(!platform && staffCan("audit-logs")) && <button className={`nav-item ${page === "audit-logs" ? "active" : ""}`} onClick={() => setPage("audit-logs")}><ScrollText size={18} aria-hidden="true"/> Audit Logs</button>}

          <button className="logout-button" onClick={handleLogout}>Log out</button>
        </aside>

        <div className="kcms-live-layout kcms-platform-layout">
        <section ref={mainScrollRef} className={`main-content kcms-page-${page} ${platform ? "kcms-mode-platform" : "kcms-mode-streamer"} ${["giveaways", "bonus-hunts", "tournaments"].includes(page) ? "" : "kcms-clean-layout"}`}>
          <header className="topbar">
            <div>
              <div className="eyebrow">
                WORKSPACE / {page.toUpperCase()}
              </div>
              <h1>
              {platform ? (ownerNav.find(item=>item.page===page)?.label || "Platform Overview") : page === "audit-logs" ? "Audit Logs"
                : page === "obs-overlays" ? "OBS Overlay Studio"
                : page === "predictions" ? "Discord Predictions"
                : page === "bonus-hunts" ? "Bonus Hunt Management"
                  : page === "tournaments" ? "Tournament Management"
                : page === "community"
                  ? "Community Management"
                  : page === "commands"
                    ? "Commands & Timers"
                  : page === "team" ? "Team Management"
                  : page === "settings"
                    ? "Settings"
                  : page === "giveaways"
                    ? "Giveaway Live Control"
                    : page === "points-shop"
                      ? "Points & Shop Management"
                      : page === "slot-queue" ? "Slot Queue Management" : "Streamer Dashboard"}
              </h1>
            </div>

            <div className="account">
              <div className="avatar">
                {(session.data?.username || username || "U")[0].toUpperCase()}
              </div>
              <div>
                <strong>Account: {session.data?.username || username}</strong>
                <small>
                  {platform ? "Platform Owner" : "Streamer Account"}
                </small>
              </div>
            </div>
          </header>

          {dashboardError && (
            <div className="error-message dashboard-error">
              {dashboardError}
            </div>
          )}

          <Suspense fallback={<div className="content-card" role="status">Loading workspace…</div>}>
          {!platform && session.data?.streamer?.id && <PlatformNotice key={session.data.streamer.id} streamerId={Number(session.data.streamer.id)}/> }
          {platform && page==="owner-database" && <Suspense fallback={<p role="status">Loading database management…</p>}><OwnerDatabase/></Suspense>}
          {platform && page==="owner-intelligence" && <Suspense fallback={<p role="status">Loading community intelligence…</p>}><CommunityIntelligence/></Suspense>}
          {platform && (page==="owner-control"||page==="owner-backups"||page==="owner-settings") && <Suspense fallback={<p role="status">Loading platform workspace…</p>}><div className="content-card kcms-owner-control nv-owner-workspace"><PlatformOperations key={page} selected={null} scope={page==="owner-control"?"platform":page==="owner-backups"?"backups":"settings"} onChanged={()=>{}}/></div></Suspense>}
          {platform && (page==="owner-services"||page==="owner-community"||page==="owner-staff"||page==="owner-security"||page==="owner-network") && <Suspense fallback={<p role="status">Loading restricted workspace…</p>}><PlatformControl key={page} workspace={page==="owner-services"?"streamer":page==="owner-community"?"community":page==="owner-staff"?"staff":page==="owner-security"?"security":"network"}/></Suspense>}
          {platform && page === "overview" && (
            <>
              <div className="welcome">
                <div className="eyebrow">CONTROL CENTER</div>
                <h2>Manage your platform.</h2>
                <p>
                  Manage streamer tenants, service access and platform activity.
                </p>
              </div>

              <div className="stat-grid">
                <div className="stat-card">
                  <span>Streamer Accounts</span>
                  <strong><AnimatedValue value={loadingStreamers?null:streamers.length}/></strong>
                  <small>Total registered streamers</small>
                </div>

                <div className="stat-card">
                  <span>Active Services</span>
                  <strong><AnimatedValue value={loadingStreamers?null:activeCount}/></strong>
                  <small>Currently active</small>
                </div>

                <div className="stat-card">
                  <span>Suspended Services</span>
                  <strong><AnimatedValue value={loadingStreamers?null:suspendedCount}/></strong>
                  <small>Currently suspended</small>
                </div>
              </div>

              <div className="kcms-owner-actions" aria-label="Platform administration shortcuts">
                <button type="button" className="kcms-owner-action" onClick={() => { setPage("streamers"); setShowCreateForm(true); }}><UsersRound size={19}/><span><strong>Create streamer</strong><small>Provision an owner and workspace</small></span></button>
                <button type="button" className="kcms-owner-action" onClick={() => setPage("streamers")}><Settings2 size={19}/><span><strong>Manage services</strong><small>Review, suspend or activate tenants</small></span></button>
                <button type="button" className="kcms-owner-action" onClick={() => setPage("audit-logs")}><ScrollText size={19}/><span><strong>Platform audit</strong><small>Review operator and streamer actions</small></span></button>
              </div>
              <div className="content-card">
                <div className="section-heading">
                  <div>
                    <h3>Streamer Accounts</h3>
                    <p>Manage all registered streamer services.</p>
                  </div>

                  <button
                    className="action-button"
                    onClick={() => setPage("streamers")}
                  >
                    Manage Streamers
                  </button>
                </div>

                {streamers.slice(0, 5).map((streamer) => (
                  <div className="streamer-row" key={streamer.id}>
                    <div>
                      <strong>{streamer.name}</strong>
                      <small>Slug: {streamer.slug}</small>
                    </div>
                    <span className={`status ${streamer.is_active ? "active-status" : "suspended-status"}`}>
                      {streamer.is_active ? "Active" : "Suspended"}
                    </span>
                  </div>
                ))}

                {!loadingStreamers && streamers.length === 0 && (
                  <p>No streamer accounts registered yet.</p>
                )}
              </div>
            </>
          )}

          {platform && page === "streamers" && (
            <>
              <div className="welcome">
                <div className="eyebrow">TENANT MANAGEMENT</div>
                <h2>Streamer accounts.</h2>
                <p>
                  Create streamer workspaces and manage their service access.
                </p>
              </div>

              <div className="section-heading">
                <div>
                  <h3>All Streamers ({streamers.length})</h3>
                  <p>Manage streamer accounts and their owner access.</p>
                </div>

                <button
                  className="action-button"
                  onClick={() => setShowCreateForm(!showCreateForm)}
                >
                  {showCreateForm ? "Close Form" : "+ Add Streamer"}
                </button>
              </div>

              {showCreateForm && (
                <div className="content-card create-form-card">
                  <h3>Create New Streamer</h3>
                  <p>
                    This creates a streamer workspace and its initial Owner account.
                  </p>

                  <form onSubmit={handleCreateStreamer}>
                    <div className="form-grid">
                      <label>
                        Streamer Name *
                        <input
                          required
                          maxLength={100}
                          value={form.name}
                          onChange={(e) =>
                            setForm({ ...form, name: e.target.value })
                          }
                          placeholder="Example Streamer"
                        />
                      </label>

                      <label>
                        Streamer Slug *
                        <input
                          required
                          minLength={2}
                          maxLength={100}
                          pattern="[a-z0-9][a-z0-9-]*"
                          value={form.slug}
                          onChange={(e) =>
                            setForm({
                              ...form,
                              slug: e.target.value.toLowerCase(),
                            })
                          }
                          placeholder="example-streamer"
                        />
                      </label>

                      <label>
                        Owner Username *
                        <input
                          required
                          maxLength={100}
                          value={form.owner_username}
                          onChange={(e) =>
                            setForm({ ...form, owner_username: e.target.value })
                          }
                          placeholder="owner"
                        />
                      </label>

                      <label>
                        Owner Password *
                        <input
                          required
                          minLength={12}
                          maxLength={256}
                          type="password"
                          value={form.owner_password}
                          onChange={(e) =>
                            setForm({ ...form, owner_password: e.target.value })
                          }
                          placeholder="Minimum 12 characters"
                        />
                      </label>

                      <label>
                        Kick Channel ID
                        <input
                          value={form.kick_channel_id}
                          onChange={(e) =>
                            setForm({ ...form, kick_channel_id: e.target.value })
                          }
                          placeholder="Optional"
                        />
                      </label>

                      <label>
                        Discord Server ID
                        <input
                          value={form.discord_guild_id}
                          onChange={(e) =>
                            setForm({ ...form, discord_guild_id: e.target.value })
                          }
                          placeholder="Optional"
                        />
                      </label>
                    </div>

                    <button
                      className="action-button nv-form-submit"
                      type="submit"
                      disabled={savingStreamer}
                    >
                      {savingStreamer ? "Creating..." : "Create Streamer"}
                    </button>
                  </form>
                </div>
              )}

              <div className="content-card table-card">
                <div className="section-heading">
                  <h3>Registered Streamers</h3>
                  <button
                    className="secondary-button"
                    onClick={loadStreamers}
                    disabled={loadingStreamers}
                  >
                    {loadingStreamers ? "Refreshing..." : "Refresh"}
                  </button>
                </div>

                {loadingStreamers ? (
                  <p>Loading streamer accounts...</p>
                ) : streamers.length === 0 ? (
                  <p>No streamer accounts found.</p>
                ) : (
                  <div className="table-wrapper">
                    <ResponsiveTable className="streamer-table">
                      <thead>
                        <tr>
                          <th>Streamer</th>
                          <th>Slug</th>
                          <th>Status</th>
                          <th>Kick Channel</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {streamers.map((streamer) => (
                          <tr key={streamer.id}>
                            <td>
                              <strong>{streamer.name}</strong>
                              <small>ID: {streamer.id}</small>
                            </td>
                            <td>{streamer.slug}</td>
                            <td>
                              <span className={`status ${streamer.is_active ? "active-status" : "suspended-status"}`}>
                                {streamer.is_active ? "Active" : "Suspended"}
                              </span>
                            </td>
                            <td>{streamer.kick_channel_id || "Not connected"}</td>
                            <td>
                              <div className="table-actions">
                                <button
                                  className="nv-neutral-button"
                                  onClick={() => openStreamerDetails(streamer.id)}
                                >
                                  Details
                                </button>
                                <button
                                  className={streamer.is_active ? "danger-button" : "action-button"}
                                  onClick={() => handleStatusChange(streamer)}
                                >
                                  {streamer.is_active ? "Suspend" : "Activate"}
                                </button>
                                <button
                                  className="danger-button"
                                  disabled={streamer.is_active || deletingStreamer}
                                  title={streamer.is_active ? "Suspend this streamer before deleting" : "Permanently delete streamer"}
                                  onClick={() => void handleDeleteStreamer(streamer)}
                                >
                                  Delete
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </ResponsiveTable>
                  </div>
                )}
              </div>

              {selectedStreamer && (
                <div className="content-card detail-card nv-streamer-details">
                  <div className="section-heading">
                    <h3>Streamer Details</h3>
                    <button
                      className="nv-neutral-button"
                      onClick={() => setSelectedStreamer(null)}
                    >
                      Close
                    </button>
                  </div>

                  {detailLoading ? (
                    <p>Loading details...</p>
                  ) : (
                    <>
                      <div className="detail-grid">
                        <div>
                          <small>Name</small>
                          <strong>{selectedStreamer.streamer.name}</strong>
                        </div>
                        <div>
                          <small>Slug</small>
                          <strong>{selectedStreamer.streamer.slug}</strong>
                        </div>
                        <div>
                          <small>Service Status</small>
                          <strong className={`status ${selectedStreamer.streamer.is_active ? "active-status" : "suspended-status"}`}>
                            {selectedStreamer.streamer.is_active ? "Active" : "Suspended"}
                          </strong>
                        </div>
                        <div>
                          <small>Discord Server ID</small>
                          <strong>{selectedStreamer.streamer.discord_guild_id || "Not connected"}</strong>
                        </div>
                      </div>

                      <button className="secondary-button" disabled={detailLoading} onClick={async()=>{
                        try {
                          const id=selectedStreamer.streamer.id;
                          const response=await api.post(`/platform/streamers/${id}/community/export`,{}, {responseType:"blob"});
                          const url=URL.createObjectURL(response.data);
                          const link=document.createElement("a"); link.href=url; link.download=`kcms-community-${id}.csv`; link.click();
                          window.setTimeout(()=>URL.revokeObjectURL(url),1000);
                        } catch { await uiAlert("Community export failed. Check platform access or export limit."); }
                      }}>Export registered community (CSV)</button>
                      <h3>Dashboard Accounts</h3>
                      <div className="kcms-bounded-list nv-detail-list" role="region" aria-label="Dashboard accounts" tabIndex={0}>{selectedStreamer.dashboard_accounts?.map((account: any) => (
                        <div className="streamer-row" key={account.id}>
                          <div>
                            <strong>{account.username}</strong>
                            <small>{account.role}</small>
                          </div>
                          <span className={`status ${account.is_active ? "active-status" : "suspended-status"}`}>
                            {account.is_active ? "Active" : "Inactive"}
                          </span>
                        </div>
                      ))}</div>

                      <h3>Platform Audit Logs</h3>
                      <div className="kcms-bounded-list nv-detail-list" role="region" aria-label="Platform audit logs" tabIndex={0}>{auditLogs.length === 0 ? (
                        <p>No platform audit logs found.</p>
                      ) : (
                        auditLogs.map((log) => (
                          <div className="streamer-row" key={log.id}>
                            <div>
                              <strong>{log.action}</strong>
                              <small>{log.created_at ? new Date(log.created_at).toLocaleString() : "Date unavailable"}</small>
                            </div>
                            <small>{log.actor_role}</small>
                          </div>
                        ))
                      )}</div>
                    </>
                  )}
                </div>
              )}
            </>
          )}

          {page==="unavailable" && (routeError?<div className="content-card" role="alert">{routeError}</div>:checkingRoute?<div className="content-card" role="status">Checking your session...</div>:<div className="content-card" role="alert"><h3>Section unavailable</h3><p>{platform?"This dashboard section is not available in your workspace.":"This dashboard section is not enabled for your account. Contact your Streamer Owner."}</p></div>)}
          {!platform && staffCan("overview") && page === "overview" && (
            <>
              <div className="welcome">
                <div className="eyebrow">COMMUNITY CONTROL CENTER</div>
                <h2>{session.data?.streamer?.name || "Your community"}</h2>
              </div>

              <div className="stat-grid">
                <div className="stat-card">
                  <span>Total Members</span>
                  <strong><AnimatedValue value={loadingOverview?null:visibleOverview?.members.total}/></strong>
                  <small>Registered community members</small>
                </div>

                <div className="stat-card">
                  <span>Approved Members</span>
                  <strong><AnimatedValue value={loadingOverview?null:visibleOverview?.members.approved}/></strong>
                  <small>Approved registrations</small>
                </div>

                <div className="stat-card">
                  <span>Under Review</span>
                  <strong><AnimatedValue value={loadingOverview?null:visibleOverview?.members.review}/></strong>
                  <small>Registrations needing review</small>
                </div>

                <div className="stat-card">
                  <span>Active Giveaways</span>
                  <strong><AnimatedValue value={loadingOverview?null:visibleOverview?.giveaways.active}/></strong>
                  <small>Currently running</small>
                </div>
              </div>

              <div className="stat-grid">
                <div className="stat-card">
                  <span>Community Points Issued</span>
                  <strong>
                    <AnimatedValue value={loadingOverview?null:visibleOverview?.points.total_issued??0} group/>
                  </strong>
                  <small>Total lifetime points earned</small>
                </div>
              </div>

              <div className="content-card">
                <div className="section-heading">
                  <div>
                    <h3>Recent Community Activity</h3>
                    <p>Latest meaningful recorded actions in your workspace. Routine events remain available.</p><label className="nv-inline-switch"><input type="checkbox" role="switch" checked={showRoutineActivity} onChange={e=>setShowRoutineActivity(e.target.checked)}/><span>Show routine events</span></label>
                  </div>

                    <button className="danger-button" onClick={() => void handleClearOverviewActivity()}
                      disabled={!visibleOverview?.recent_activity.length}>Clear Logs</button>
                    <button
                    className="secondary-button"
                    onClick={() => void loadDashboardOverview(session.data.streamer.id)}
                    disabled={loadingOverview}
                  >
                    {loadingOverview ? "Refreshing..." : "Refresh"}
                  </button>
                </div>

                <div className="kcms-bounded-list" role="region" aria-label="Recent community activity" tabIndex={0}>{loadingOverview && !visibleOverview ? (
                  <p>Loading community activity...</p>
                ) : overviewActivity.length ? (
                  overviewActivity.map((event) => (
                    <div className="streamer-row" key={event.id}>
                      <div>
                        <strong>
                          {event.action.replace(/_/g, " ")}
                        </strong>
                        <small>
                          {event.created_at
                            ? new Date(event.created_at).toLocaleString()
                            : "Date unavailable"}
                        </small>
                      </div>
                      <small>
                        {event.actor_role || event.source || "System"}
                      </small>
                    </div>
                  ))
                ) : (
                  <p>{visibleOverview?.recent_activity.length?"No matching activity in the latest records. Enable routine events to see all loaded activity.":"No community activity recorded yet."}</p>
                )}</div>
              </div>
            </>
          )}

          {!platform && staffCan("community") && page === "community" && (
            <>
              <div className="welcome">
                <div className="eyebrow">MEMBER MANAGEMENT</div>
                <h2>Your community members.</h2>
                <p>Search registrations, review member details and manage approval status.</p>
              </div>

              <div className="content-card">
                <div className="section-heading">
                  <div>
                    <h3>Community Members ({members.length})</h3>
                    <p>Members belonging to your streamer workspace.</p>
                  </div>
                  <button
                    className="secondary-button"
                    onClick={loadMembers}
                    disabled={loadingMembers}
                  >
                    {loadingMembers ? "Loading..." : "Refresh"}
                  </button>
                </div>

                <div className="form-grid">
                  <label>
                    Search members
                    <input
                      value={memberSearch}
                      onChange={(e) => setMemberSearch(e.target.value)}
                      placeholder="Discord, Kick or Rainbet username"
                    />
                  </label>

                  <label>
                    Filter by status
                    <ThemedSelect
                      value={memberStatus}
                      onChange={(e) => setMemberStatus(e.target.value)}
                    >
                      <option value="">All members</option>
                      <option value="approved">Approved</option>
                      <option value="review">Under review</option>
                    </ThemedSelect>
                  </label>
                </div>

                <div className="table-actions">
                  <button className="action-button" onClick={loadMembers}>
                    Apply Filters
                  </button>
                  <button
                    className="nv-neutral-button"
                    onClick={() => {
                      setMemberSearch("");
                      setMemberStatus("");
                    }}
                  >
                    Clear Filters
                  </button>
                </div>

                {loadingMembers ? (
                  <p>Loading community members...</p>
                ) : members.length === 0 ? (
                  <p>No community members found.</p>
                ) : (
                  <div className="table-wrapper">
                    <ResponsiveTable className="streamer-table">
                      <thead>
                        <tr>
                          <th>Discord ID</th>
                          <th>Kick Username</th>
                          <th>Rainbet Username</th>
                          <th>Status</th>
                          <th>Registered</th>
                          <th>Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {members.map((member) => (
                          <tr key={member.id}>
                            <td>{member.discord_id}</td>
                            <td>{member.kick_username || "-"}</td>
                            <td>{member.rainbet_username || "-"}</td>
                            <td>
                              <span className={`status ${
                                member.status === "approved"
                                  ? "active-status"
                                  : "suspended-status"
                              }`}>
                                {member.status === "approved" ? "Approved" : "Review"}
                              </span>
                            </td>
                            <td>
                              {member.created_at
                                ? new Date(member.created_at).toLocaleDateString()
                                : "-"}
                            </td>
                            <td>
                              <button
                                className="nv-neutral-button"
                                onClick={() => setEditingMember({ ...member })}
                              >
                                Edit
                              </button>
                              {['owner', 'admin'].includes(session.data?.account?.role) && (
                                <button type="button" className="danger-button" style={{marginLeft: 8, color: "var(--error)"}}
                                  disabled={savingMember} onClick={() => handleDeleteMember(member)}>
                                  Delete
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </ResponsiveTable>
                  </div>
                )}
              </div>


              {editingMember && (
                <div className="content-card create-form-card">
                  <h3>Edit Member #{editingMember.id}</h3>
                  <p>Update this member's usernames or approval status.</p>

                  <div className="form-grid">
                    <label>
                      Discord ID
                      <input value={editingMember.discord_id} disabled />
                    </label>

                    <label>
                      Kick Username
                      <input
                        value={editingMember.kick_username || ""}
                        onChange={(e) =>
                          setEditingMember({
                            ...editingMember,
                            kick_username: e.target.value,
                          })
                        }
                      />
                    </label>

                    <label>
                      Rainbet Username
                      <input
                        value={editingMember.rainbet_username || ""}
                        onChange={(e) =>
                          setEditingMember({
                            ...editingMember,
                            rainbet_username: e.target.value,
                          })
                        }
                      />
                    </label>

                    <label>
                      Member Status
                      <ThemedSelect
                        value={editingMember.status}
                        onChange={(e) =>
                          setEditingMember({
                            ...editingMember,
                            status: e.target.value as "approved" | "review",
                          })
                        }
                      >
                        <option value="approved">Approved</option>
                        <option value="review">Under Review</option>
                      </ThemedSelect>
                    </label>
                  </div>

                  <div className="table-actions">
                    <button
                      className="action-button"
                      onClick={handleSaveMember}
                      disabled={savingMember}
                    >
                      {savingMember ? "Saving..." : "Save Changes"}
                    </button>
                    <button
                      className="nv-neutral-button"
                      onClick={() => setEditingMember(null)}
                      disabled={savingMember}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
          {!platform && staffCan("giveaways") && page === "giveaways" && (
            <>
              <div className="welcome">
                <div className="eyebrow">COMMUNITY ENGAGEMENT</div>
                <h2>Giveaway Arena</h2>
                <p>Live giveaway controls, winner reel and Kick chat in one screen.</p>
              </div>

              <div className="kcms-gw-board">
              <div className="content-card kcms-gw-start">
                <div className="section-heading">
                  <div><h3>Keyword</h3></div>
                </div>

                <div className="form-grid">
                  <label>
                    Entry Keyword
                    <input
                      value={giveawayKeyword}
                      onChange={(e) => {keywordDirty.current=true;setGiveawayKeyword(e.target.value);}}
                      maxLength={100}
                      placeholder="Example: !enter"
                    />
                  </label>
                </div>

                <button
                  className="action-button"
                  onClick={handleStartGiveaway}
                  disabled={savingGiveaway || giveawayActionBusy || !!winnerReveal || !!pendingDraw.current || !giveawayKeyword.trim()}
                >
                  {savingGiveaway ? "Saving..." : "Save Keyword"}
                </button>
              </div>

              <div className="content-card kcms-gw-active">
                <div className="section-heading nv-gw-entrants-heading">
                  <div>
                    <h3>Entrants & Entry Controls</h3>
                  </div>
                  <button
                    className="nv-gw-quiet-button nv-gw-refresh"
                    aria-label="Refresh giveaway" title="Refresh giveaway"
                    onClick={loadGiveaways}
                    disabled={loadingGiveaways}
                  >
                    <RefreshCw size={15} aria-hidden="true"/><span>{loadingGiveaways ? "Refreshing…" : "Refresh"}</span>
                  </button>
                </div>

                {loadingGiveaways ? (
                  <p>Loading giveaways...</p>
                ) : activeGiveaway ? (
                  <>
                    <div className="detail-grid">
                      <div>
                        <small>Keyword</small>
                        <strong>{activeGiveaway.keyword}</strong>
                      </div>
                      <div>
                        <small>Entries</small>
                        <strong><AnimatedValue value={activeGiveaway.entry_count}/></strong>
                      </div>

                    </div>

                    {revealedWinners && revealedGiveawayId===activeGiveaway.id && !winnerReveal && !drawSnapshot && <div className="nv-message-preview nv-winner-reveal" role="status"><small>Selected winners</small><div>{revealedWinners}</div></div>}
                    <div className="nv-gw-entry-state">
                      <strong>Entries: {activeGiveaway.control?.paused ? "Paused" : "Open"}</strong>
                      <button className="nv-gw-quiet-button" disabled={giveawayActionBusy}
                        onClick={() => handleToggleGiveawayPaused(activeGiveaway.id, !activeGiveaway.control?.paused)}>
                        {activeGiveaway.control?.paused ? <Play size={14} aria-hidden="true"/> : <Pause size={14} aria-hidden="true"/>}<span>{activeGiveaway.control?.paused ? "Resume Entries" : "Pause Entries"}</span>
                      </button>

                    </div>
                    <div className="section-heading" style={{ marginTop: 20 }}>
                      <div>
                        <h3>Entered Participants (<AnimatedValue value={giveawayEntries.length}/>)</h3>

                      </div>

                    </div>
                    <div className="nv-participants" role="region" aria-label="Entered participants" tabIndex={0}>
                      {giveawayEntries.length===0?<div className="kcms-gw-empty-entries">No entrants yet. Viewers can join through Kick chat.</div>:giveawayEntries.map((entry,index)=><article className="nv-participant" key={entry.id}>
                        <strong className="nv-participant-kick" title={`${entry.kick_username}${entry.excluded?" (Excluded)":""}`}>#{index+1} · {entry.kick_username}{entry.excluded?" (Excluded)":""}</strong>
                        <small className="nv-participant-rainbet" title={`Rainbet: ${entry.rainbet_username||"-"}`}>{entry.rainbet_username||"-"}</small>
                        <div className="nv-participant-actions">
                          {entry.excluded?<button type="button" className="nv-gw-icon-button" title="Restore participant" aria-label={`Restore ${entry.kick_username}`} disabled={giveawayActionBusy} onClick={()=>handleRestoreEntry(activeGiveaway.id,entry)}><RotateCcw size={14} aria-hidden="true"/></button>:<button type="button" className="nv-gw-icon-button" title="Exclude participant" aria-label={`Exclude ${entry.kick_username}`} disabled={giveawayActionBusy} onClick={()=>handleExcludeEntry(activeGiveaway.id,entry)}><Ban size={14} aria-hidden="true"/></button>}
                          <button type="button" className="nv-gw-icon-button nv-gw-remove" title="Remove participant" aria-label={`Remove ${entry.kick_username}`} disabled={giveawayActionBusy} onClick={()=>handleRemoveGiveawayEntry(activeGiveaway.id,entry)}><X size={15} aria-hidden="true"/></button>
                        </div></article>)}
                    </div>

                    <div className="table-actions nv-gw-footer">
                      <button className="danger-button" disabled={giveawayActionBusy || !!winnerReveal || !!pendingDraw.current} onClick={() => handleClearGiveawayEntries(activeGiveaway.id)}>
                        Clear Queue
                      </button>

                    </div>
                  </>
                ) : (
                  <p>Save an entry keyword to open the queue.</p>
                )}
              </div>

              <div className="kcms-gw-center">
                <section className="kcms-gw-stage" aria-label="Live giveaway winner stage">
                  <div className="kcms-gw-stage-top">
                    <div>
                      <span className="kcms-gw-kicker">LIVE DRAW</span>
                      <h3>Winner Reel</h3>
                    </div>
                    <span className={`kcms-gw-stage-status ${activeGiveaway ? "is-live" : ""}`}>
                      {winnerReveal ? "DRAWING" : revealedWinners ? "WINNER SELECTED" : activeGiveaway ? "READY" : "NO GIVEAWAY"}
                    </span>
                  </div>
                  <div className={`kcms-gw-reel-window ${winnerReveal ? "is-rolling" : ""}`} role="status" aria-live={winnerReveal ? "off" : "polite"}>
                    <div className="kcms-gw-reel-track">
                      {winnerReveal ? (
                        <div className="kcms-gw-spinning-track kcms-gw-verified-track" key={winnerReveal.drawId} ref={reelTrackRef} aria-hidden="true" data-draw-id={winnerReveal.drawId}>
                          {winnerReveal.rows.map((name, i) => (
                            <div className="kcms-gw-spinning-name" key={i} data-reel-landing={i === winnerReveal.landingIndex ? "true" : undefined}>
                              <span className="sv-reel-name" title={name}>{name}</span>
                            </div>
                          ))}
                        </div>
                      ) : revealedWinners ? (
                        <>
                          <div className="kcms-gw-reel-line faded">WINNER SELECTED</div>
                          <div className="kcms-gw-reel-line center result nv-winner-reveal"><span className="sv-reel-result" title={revealedWinners} tabIndex={0}>{revealedWinners}</span></div>
                          <div className="kcms-gw-reel-line faded">CHECK WINNER CLAIMS</div>
                        </>
                      ) : (
                        <>
                          <div className="kcms-gw-reel-line faded">{giveawayEntries[0]?.kick_username || "Waiting for players"}</div>
                          <div className="kcms-gw-reel-line center">{activeGiveaway ? "READY TO DRAW" : "SAVE ENTRY KEYWORD"}</div>
                          <div className="kcms-gw-reel-line faded">{giveawayEntries[1]?.kick_username || "Entries appear live"}</div>
                        </>
                      )}
                    </div>
                    {winnerReveal && <span className="kcms-gw-reel-focus" aria-hidden="true" />}
                    <span className="kcms-gw-reel-indicator" aria-hidden="true" />
                  </div>
                  <p className="kcms-gw-stage-subtitle">The server selects winners securely. The reel is the visual reveal.</p>
                  <div className="kcms-gw-stage-actions">
                    <button className="action-button" disabled={!activeGiveaway || giveawayActionBusy || winnerReveal !== null || giveawayEntries.length === 0}
                      onClick={() => activeGiveaway && handleDrawGiveaway(activeGiveaway.id)}>
                      {winnerReveal ? "Rolling..." : "Draw Winner"}
                    </button>
                    <button className="secondary-button" disabled={giveawayActionBusy || !!winnerReveal || !revealedWinners} onClick={() => {setRevealedWinners("");setRevealedGiveawayId(null);}}>Reset Reel</button>
                  </div>
                </section>
                <LiveKickChat canSend={session.data?.account?.role === "owner" || session.data?.role === "admin"} />
              </div>
              <div className="kcms-gw-right">
              <div className="content-card kcms-gw-claims">
                <div className="section-heading"><div>
                  <h3>Winners & Payouts</h3>
                  <p>Claim window: 30 seconds.</p>
                </div></div>
                {visibleWinnerClaims.filter((claim) => !claim.payout && claim.status !== "dismissed").length === 0
                  ? <p className="kcms-gw-empty-claims">No pending winner claims.</p>
                  : visibleWinnerClaims.filter((claim) => !claim.payout && claim.status !== "dismissed").map((claim) => {
                    const key = `${claim.draw_id}:${claim.user_id}`;
                    const seconds = Math.max(0, Math.ceil((new Date(claim.deadline).getTime() - countdownNow) / 1000));
                    const expired = claim.status === "expired" || (claim.status === "awaiting" && seconds === 0);
                    return <div key={key} className="content-card nv-winner-reveal nv-claim-card">
                      <div className="nv-claim-heading">
                        <div><h3>{claim.kick_username} <small>• Draw #{claim.draw_id}</small></h3>
                          <p>{expired ? "Claim expired" : claim.status === "confirmed" ? "Claim confirmed" : "Awaiting response"}</p>
                        </div>
                        {claim.status === "awaiting" && !expired && <strong className="nv-claim-countdown">{seconds}s</strong>}
                        {expired && !claim.payout && ["owner", "admin"].includes(session.data?.account?.role) && <button type="button" className="danger-button nv-claim-dismiss" title="Dismiss expired claim" aria-label={`Dismiss expired claim for ${claim.kick_username}`} disabled={giveawayActionBusy} onClick={() => handleDismissExpiredClaim(claim)}>×</button>}
                      </div>
                      <div className="nv-claim-rainbet">
                        <span>Rainbet: <strong>{claim.rainbet_username || "Not registered"}</strong></span>
                        <button className="secondary-button" onClick={() => void navigator.clipboard.writeText(claim.rainbet_username || "")} disabled={!claim.rainbet_username}>Copy Rainbet</button>
                      </div>
                      {expired && !claim.payout && ["owner", "admin"].includes(session.data?.account?.role) && <div className="nv-claim-actions">
                        <button className="secondary-button" disabled={giveawayActionBusy} onClick={() => handleOverrideExpiredClaim(claim)}>Approve Manually</button>
                      </div>}
                      {claim.status === "confirmed" && <div className="nv-claim-payout">
                          <label>Amount <input type="number" min="0.01" step="0.01" placeholder="Amount" value={payoutAmounts[key] || ""}
                            onChange={(e) => setPayoutAmounts((old) => ({...old,[key]:e.target.value}))}/></label>
                          <label>Unit <ThemedSelect value={payoutUnits[key] || "INR"}
                            onChange={(e) => setPayoutUnits((old) => ({...old,[key]:e.target.value}))}>
                            <option value="INR">INR</option><option value="USD">USD</option><option value="EUR">EUR</option><option value="POINTS">POINTS</option>
                          </ThemedSelect></label>
                          <button className="action-button" disabled={giveawayActionBusy} onClick={() => handleConfirmPayout(claim)}>Confirm Payout & Notify</button>
                        </div>}
                    </div>;
                  })}
              </div>

              </div>
              </div>

              <div className="content-card kcms-gw-history">
                <div className="nv-gw-history-heading"><h3>Giveaway History ({prizeTotal})</h3><button className="secondary-button" aria-expanded={historyExpanded} onClick={() => setHistoryExpanded(!historyExpanded)}>{historyExpanded ? "Hide History" : "Show History"}</button></div>
                {historyExpanded && <div>
                {prizeHistory.length===0?<p>No confirmed prizes recorded.</p>:<div className="table-wrapper"><ResponsiveTable className="streamer-table"><thead><tr><th>Kick winner</th><th>Rainbet</th><th>Prize</th><th>Confirmed</th><th>Notification</th><th>Draw / method</th></tr></thead><tbody>
                {prizeHistory.map(r=><tr key={`${r.draw_id}:${r.user_id}`}><td>{r.kick_username}</td><td>{r.rainbet_username||"—"}</td><td>{r.amount} {r.unit}</td><td>{r.confirmed_at?new Date(r.confirmed_at).toLocaleString():"—"}</td><td>{r.notification.replace(/_/g," ")}</td><td>#{r.draw_id} · {r.draw_method||"legacy"}</td></tr>)}
                </tbody></ResponsiveTable></div>}
                <div className="table-actions"><button className="secondary-button" disabled={prizeOffset===0||loadingGiveaways} onClick={()=>setPrizeOffset(n=>Math.max(0,n-50))}>Previous</button><span>{prizeTotal?prizeOffset+1:0}–{Math.min(prizeTotal,prizeOffset+50)} of {prizeTotal}</span><button className="secondary-button" disabled={prizeOffset+50>=prizeTotal||loadingGiveaways} onClick={()=>setPrizeOffset(n=>n+50)}>Next</button></div>
                <button className="secondary-button" style={{marginTop:16}} onClick={()=>setArchiveExpanded(v=>!v)}>{archiveExpanded?"Hide":"Show"} historical draw archive</button>
                {archiveExpanded&&<div><p>Read existing draw results, including older multi-winner draws. Prize history above is independent of queue resets.</p>
                {giveaways.length === 0 ? (
                  <p>No giveaway history yet.</p>
                ) : (
                  <div className="table-wrapper">
                    <ResponsiveTable className="streamer-table">
                      <thead>
                        <tr>
                          <th>Keyword</th>
                          <th>Entries</th>
                          <th>Status</th>
                          <th>Recorded winners</th>
                          <th>Created</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {visibleGiveaways.map((giveaway) => (
                          <tr key={giveaway.id}>
                            <td>{giveaway.keyword}</td>
                            <td>{giveaway.entry_count}</td>
                            <td>
                              <span className={`status ${
                                giveaway.is_active ? "active-status" : "suspended-status"
                              }`}>
                                {giveaway.is_active ? "Active" : "Ended"}
                              </span>
                            </td>
                            <td>{giveaway.winner_records?.length ? giveaway.winner_records.map(d=><div key={d.draw_id}>#{d.draw_id}: {d.winners.map(w=>`${w.kick_username}${w.rainbet_username?` (${w.rainbet_username})`:""}`).join(", ")} <small>{d.draw_method}</small></div>) : giveaway.winner_rainbet_username || "-"}</td>
                            <td>
                              {giveaway.created_at
                                ? new Date(giveaway.created_at).toLocaleString()
                                : "-"}
                            </td>
                            <td>
                              <div className="table-actions">
                                <button className="secondary-button" onClick={() => toggleHistoryEntries(giveaway.id)}>
                                  {historyEntriesId === giveaway.id ? "Hide Entries" : "View Entries"}
                                </button>
                                {!giveaway.is_active && (giveaway.draw_count ?? 0) > 0 && <button className="secondary-button" disabled={giveawayActionBusy || winnerReveal !== null} onClick={() => handleRerollGiveaway(giveaway.id)}>Reroll</button>}
                                {!giveaway.is_active && <button className="danger-button" disabled={giveawayActionBusy} onClick={() => handleDeleteCompletedGiveaway(giveaway)}>Delete</button>}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </ResponsiveTable>
                  </div>
                )}
                {historyEntriesId !== null && (
                  <div className="content-card" style={{ marginTop: 16 }}>
                    <h3>Giveaway #{historyEntriesId} Participants ({historyEntries.length})</h3>
                    {historyEntries.length === 0 ? <p>No entries recorded.</p> : (
                      <div className="table-wrapper"><ResponsiveTable className="streamer-table">
                        <thead><tr><th>Kick Username</th><th>Rainbet Username</th><th>Entry Time</th></tr></thead>
                        <tbody>{historyEntries.map((entry) => <tr key={entry.id}>
                          <td>{entry.kick_username}</td><td>{entry.rainbet_username || "-"}</td>
                          <td>{entry.entered_at ? new Date(entry.entered_at).toLocaleString() : "-"}</td>
                        </tr>)}</tbody>
                      </ResponsiveTable></div>
                    )}
                  </div>
                )}
                </div>}
                </div>}
              </div>
            </>
          )}

          {!platform && staffCan("settings") && page === "settings" && (
            <>
              <div className="welcome kcms-compact-welcome"><div className="eyebrow">INTEGRATIONS</div>
                <h2>Streamer Settings</h2><p>Configure your account, integrations and backups.</p></div>
              <div className="content-card nv-fixed-settings-nav"><nav className="nv-tabs" aria-label="Settings sections" style={{display:"flex",gap:8,flexWrap:"wrap"}}>{[["profile","Profile"],["kick","Kick"],["discord","Discord setup"],["notifications","Notifications"],...(session.data?.account?.role==="owner"?[["backup","Backup & restore"]]:[])].map(([id,label])=><button type="button" key={id} aria-pressed={settingsSection===id} className={settingsSection===id?"action-button":"secondary-button"} onClick={()=>setSettingsSection(id)}>{label}</button>)}</nav></div>
              {settingsSection==="profile"&&<div className="content-card"><h3>Account profile</h3><div className="detail-grid"><div><small>Streamer</small><strong>{session.data?.streamer?.name}</strong></div><div><small>Username</small><strong>{session.data?.account?.username}</strong></div><div><small>Role</small><strong>{session.data?.account?.role}</strong></div></div></div>}
              <div hidden={settingsSection!=="discord"}><StreamerOnboarding showKick={false}/></div>
              {session.data?.account?.role === "owner" && <div hidden={settingsSection!=="backup"}><ConfigurationTransfer /></div>}
              <div hidden={settingsSection!=="kick"}><KickConnectionPanel /></div>
              <div className="nv-notification-settings" hidden={settingsSection!=="notifications"}>
              <SlotCallNotificationSettings />
              {(session.data?.account?.role === "owner" || session.data?.account?.role === "admin") && <EconomyNotificationSettings />}
              {session.data?.account?.role === "owner" && <PredictionChannelSettings />}
              <div className="content-card">
                <h3>Discord Giveaway Winner Announcements</h3>
                <p className="nv-info-panel">Choose the channel where payout confirmations will be announced. The Discord bot must have access.</p>
                <p>Discord server: {giveawayDiscordGuild ? "Connected" : "Not configured"}</p>
                <div className="kcms-notification-form">
                  <label>Discord notification channel
                  <ThemedSelect aria-label="Discord notification channel" value={giveawayDiscordChannel}
                    onChange={(e) => setGiveawayDiscordChannel(e.target.value)}>
                    <option value="">Select a Discord text channel</option>
                    {giveawayDiscordChannel && !giveawayDiscordChannels.some(c => c.id === giveawayDiscordChannel) &&
                      <option value={giveawayDiscordChannel}>Saved channel (unavailable)</option>}
                    {giveawayDiscordChannels.map(c => <option key={c.id} value={c.id}>#{c.name}</option>)}
                  </ThemedSelect></label>
                  <ActiveNotificationMessage saved={savedGiveawayTemplate} fallback={GIVEAWAY_DEFAULT} />
                  <label>Custom payout announcement (empty = original default)<textarea rows={4} maxLength={1200} value={giveawayMessageTemplate} onChange={e=>setGiveawayMessageTemplate(e.target.value)}/><small>Variables: {"{winner}, {kick_username}, {amount}, {unit}, {giveaway_id}"}</small></label><MessagePreview message={giveawayMessageTemplate} fallback={GIVEAWAY_DEFAULT}/>
                  <div className="kcms-notification-actions">
                    <button type="button" className="secondary-button kcms-notification-restore" onClick={()=>setGiveawayMessageTemplate("")}>Restore default</button>
                    <button className="action-button nv-compact-save" onClick={handleSaveGiveawayDiscordChannel}>Save Announcement Settings</button>
                    <button className="secondary-button" onClick={() => void handleTestGiveawayDiscord()}>Send Test Notification</button>
                  </div>
                </div>
                {discordChannelLookupError && <p className="error-message">{discordChannelLookupError}</p>}
              </div>

              <div className="content-card">
                <div className="section-heading"><div><h3>Discord Giveaway Delivery Status</h3>
                  <p>Announcements are queued only after the payout is confirmed. The Discord bot must be running.</p></div>
                  <button className="danger-button" disabled={giveawayNotifications.length === 0}
                    onClick={() => void handleClearGiveawayDeliveryStatus()}>Clear Status</button></div>
                {giveawayNotifications.length === 0 ? <p>No payout notifications queued yet. Confirm a winner payout first.</p> :
                  <div className="table-wrapper nv-deliveries"><ResponsiveTable className="streamer-table"><thead><tr><th>Status</th><th>Destination</th><th>Message</th><th>Error / Action</th></tr></thead><tbody>
                    {giveawayNotifications.map((item) => <tr key={item.id}>
                      <td>{item.status} (attempts: {item.attempts})</td><td>{item.channel_id}</td><td>{item.content}</td>
                      <td>{item.last_error || "—"}{item.status === "failed" && <button className="secondary-button" onClick={() => void handleRetryGiveawayNotification(item.id)}>Retry failed delivery</button>}</td>
                    </tr>)}
                  </tbody></ResponsiveTable></div>}
              </div>
              </div>
            </>
          )}
          {!platform && page === "team" && session.data?.account?.role === "owner" && <TeamManagementPage key={session.data?.streamer?.id + ":" + session.data?.username} />}
          {page === "audit-logs" && (platform || staffCan("audit-logs")) && <AuditLogsPage mode={session.mode} streamers={streamers} />}
          {!platform && staffCan("predictions") && page === "predictions" && <HuntPredictionsPage />}
          {!platform && staffCan("bonus-hunts") && page === "bonus-hunts" && <HuntsTournamentsPage kind="hunts" />}
          {!platform && staffCan("tournaments") && page === "tournaments" && <HuntsTournamentsPage kind="tournaments" />}
          {!platform && staffCan("commands") && page === "commands" && <ChatCommandsPage />}
          {!platform && staffCan("points-shop") && page === "points-shop" && <PointsShopPage />}
          {!platform && staffCan("slot-queue") && page === "slot-queue" && <SlotQueuePage />}
          {!platform && page === "obs-overlays" && session.data?.account?.role === "owner" && <ObsStudio key={session.data?.streamer?.id} />}
          </Suspense>
        </section>
        </div>
      </main>
      </ApprovedPathContext.Provider>
    );
  }

  return (
    <main className="login-page">
      <section className="login-panel">
        <div className="brand streamvolt-brand"><img className="streamvolt-wordmark" src="/streamvolt-logo.png" alt="StreamVolt"/><img className="streamvolt-mark" src="/streamvolt-icon.png" alt="" aria-hidden="true"/></div>
        <div className="eyebrow">COMMUNITY MANAGEMENT PLATFORM</div>
        <h1>Welcome back.</h1>
        <p className="subtitle">
          Sign in to access your management workspace.
        </p>

        {!fixedSurface && <div className="login-tabs">
          <button
            className={mode === "streamer" ? "selected" : ""}
            onClick={() => {
              setMode("streamer");
              void navigate("/streamer/login");
              setError("");
            }}
            type="button"
          >
            Streamer
          </button>

          <button
            className={mode === "platform" ? "selected" : ""}
            onClick={() => {
              setMode("platform");
              void navigate("/platform/login");
              setError("");
            }}
            type="button"
          >
            Platform Owner
          </button>
        </div>}
        {fixedSurface && <p className="subtitle">{fixedSurface==="platform"?"Platform Owner workspace":"Streamer workspace"}</p>}

        <form onSubmit={handleLogin}>
          {mode === "streamer" && (
            <label>
              Streamer Slug
              <input
                value={streamerSlug}
                onChange={(e) => setStreamerSlug(e.target.value)}
                placeholder="your-streamer-slug"
                required
              />
            </label>
          )}

          <label>
            Username
            <input
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter your username"
              autoComplete="username"
              required
            />
          </label>

          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              autoComplete="current-password"
              required
            />
          </label>

          {error && <div className="error-message">{error}</div>}

          <button className="submit-button" type="submit" disabled={loading}>
            {loading ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <div className="login-footer">
          Authorized dashboard accounts only. Community viewers do not have dashboard access. Dashboard sign-ins are logged for security; connection IPs may be recorded when security logging is configured.
        </div>
      </section>

      <div className="login-decoration">
        <div className="glow" />
        <div className="decoration-content">
          <div className="eyebrow">ONE PLATFORM. EVERY COMMUNITY.</div>
          <h2>Run your community.<br />Your way.</h2>
          <p>
            Giveaways, engagement, rewards and management in one place.
          </p>
        </div>
      </div>
    </main>
  );
}

export default App;
