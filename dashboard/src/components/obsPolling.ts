/** OBS request scheduling. Giveaway animation and claim timing stay responsive. */
export function overlayPollDelay(kind: string, failures = 0, idle = false): number {
  if (failures > 0) return Math.min(60000, 5000 * 2 ** Math.min(failures - 1, 4));
  if (kind === "giveaway") return 1500;
  return idle ? 10000 : 5000;
}
