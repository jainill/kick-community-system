import type { Streamer } from "./api";

/** Only accept the Kick authorization endpoint, never a provider-supplied arbitrary destination. */
export function kickBotAuthorizationUrl(value: string): string {
  const url = new URL(value);
  if (url.origin !== "https://id.kick.com" || url.pathname !== "/oauth/authorize" ||
      url.username || url.password || url.hash) {
    throw new Error("Unexpected Kick authorization destination");
  }
  return url.toString();
}

/** The existing backend requires an active tenant with a usable channel ID. */
export function eligibleBotStreamers(streamers: Streamer[]): Streamer[] {
  return streamers.filter(streamer => streamer.is_active === true &&
    typeof streamer.kick_channel_id === "string" && /^[1-9]\d*$/.test(streamer.kick_channel_id));
}
