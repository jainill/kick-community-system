// Presentation only: the server is the sole authority for winner selection.
export const REEL_LANDING_INDEX = 40;
export const REEL_DURATION_MS = 3100;
export const REEL_HOLD_MS = 750;
export type ReelWinner = { user_id: number; kick_username: string; rainbet_username?: string | null };
export type ReelResult = { drawId: number; giveawayId: number; label: string; rows: string[]; landingIndex: number };

export function prepareGiveawayReel(result: any, giveawayId: number, count: number, entrants: readonly string[]): ReelResult {
  if (!result || result.giveaway_id !== giveawayId || !Number.isInteger(result.draw_id) || result.draw_id <= 0 ||
      !Array.isArray(result.winners) || result.winners.length !== count || count < 1 || count > 25 ||
      !result.winners.every((w: any) => w && Number.isInteger(w.user_id) && typeof w.kick_username === 'string' && w.kick_username.trim() &&
        (w.rainbet_username == null || typeof w.rainbet_username === 'string')) ||
      new Set(result.winners.map((w: ReelWinner) => w.user_id)).size !== count) {
    throw new Error('The server draw result could not be verified. Refresh giveaway history and check the recorded draw before drawing again.');
  }
  const winners: ReelWinner[] = result.winners;
  const names = entrants.filter(n => typeof n === 'string' && n.trim());
  // Snapshot the decorative rows once. Polling cannot change the landing position.
  const rows = Array.from({length: 48}, (_, i) => names.length ? names[i % names.length] : 'Selecting…');
  rows[REEL_LANDING_INDEX] = winners[0].kick_username + (count > 1 ? ` (+${count - 1} more)` : '');
  return { drawId: result.draw_id, giveawayId, rows, landingIndex: REEL_LANDING_INDEX,
    label: winners.map((w, i) => `${i + 1}. ${w.kick_username} | Rainbet: ${w.rainbet_username || '-'}`).join('\n') };
}

// Drive the real rendered row, not an assumed CSS travel distance. The track
// is anchored at the focus center; offsets below are relative to that track.
// This function only animates the server-derived label; it cannot select winners.
export function startVerifiedReel(track: HTMLDivElement, onReveal: () => void): () => void {
  const landing = track.querySelector<HTMLElement>('[data-reel-landing="true"]');
  const first = track.firstElementChild as HTMLElement | null;
  let cancelled = false;
  let settled = false;
  let animation: Animation | undefined;
  let watchdog: number | undefined;
  let hold: number | undefined;
  const transformFor = (row: HTMLElement) => `translate3d(0, ${-(row.offsetTop + row.offsetHeight / 2)}px, 0)`;
  const reveal = () => { if (!cancelled) onReveal(); };
  const settle = () => {
    if (cancelled || settled) return;
    settled = true;
    window.clearTimeout(watchdog);
    // The last animation frame is not trusted: explicitly pin the target row
    // before cancelling the animation and hold it visibly at the indicator.
    if (landing) track.style.transform = transformFor(landing);
    animation?.cancel();
    track.dataset.reelPhase = 'settled';
    hold = window.setTimeout(reveal, REEL_HOLD_MS);
  };
  if (!landing || !first || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    // A missing decorative row must never turn into an invented winner.
    if (landing) track.style.transform = transformFor(landing);
    reveal();
  } else {
    track.dataset.reelPhase = 'rolling';
    track.style.transform = transformFor(first);
    try {
      animation = track.animate([
        { transform: transformFor(first) },
        { transform: transformFor(landing) },
      ], { duration: REEL_DURATION_MS, easing: 'cubic-bezier(.12,.68,.18,1)', fill: 'both' });
      void animation.finished.then(settle, settle);
      // Covers a browser that cancels/stalls its animation, but still snaps to
      // and holds the actual winner before revealing the full result.
      watchdog = window.setTimeout(settle, REEL_DURATION_MS + 250);
    } catch {
      settle();
    }
  }
  return () => {
    cancelled = true;
    window.clearTimeout(watchdog);
    window.clearTimeout(hold);
    animation?.cancel();
  };
}
