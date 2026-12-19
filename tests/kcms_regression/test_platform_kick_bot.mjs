import assert from "node:assert/strict";
import test from "node:test";
import { kickBotAuthorizationUrl, eligibleBotStreamers } from "../../dashboard/src/services/platformKickBot.ts";
import { routePath, parseDashboardRoute, canAccessRoute, selectApprovedRoute } from "../../dashboard/src/services/dashboardRoutes.ts";

test("bot authorization permits only exact official HTTPS URL", () => {
  const url = "https://id.kick.com/oauth/authorize?state=opaque";
  assert.equal(kickBotAuthorizationUrl(url), url);
  for (const bad of [
    "http://id.kick.com/oauth/authorize", "https://id.kick.com.evil.test/oauth/authorize",
    "https://id.kick.com/other", "https://id.kick.com:8443/oauth/authorize",
    "https://user:pass@id.kick.com/oauth/authorize", "https://id.kick.com/oauth/authorize#other",
    "javascript:alert(1)", "/oauth/authorize", ""
  ]) assert.throws(() => kickBotAuthorizationUrl(bad));
});

test("test chat list includes only active streamers with valid channel IDs", () => {
  const rows = [
    {id:1,is_active:true,kick_channel_id:"123"},
    {id:2,is_active:false,kick_channel_id:"123"},
    {id:3,is_active:true,kick_channel_id:null},
    {id:4,is_active:true,kick_channel_id:"NaN"},
    {id:5,is_active:true,kick_channel_id:"0"},
    {id:6,is_active:true,kick_channel_id:"987"},
  ];
  assert.deepEqual(eligibleBotStreamers(rows).map(r=>r.id), [1,6]);
});

test("bot settings URL is platform-only and waits for session approval", () => {
  const path = routePath("platform","owner-settings",{operation:"kick-bot"});
  assert.equal(path,"/platform/settings/kick-bot");
  const route = parseDashboardRoute(path);
  const owner = {mode:"platform",data:{id:1,is_active:true}};
  const inactive = {mode:"platform",data:{id:1,is_active:false}};
  assert.equal(canAccessRoute(route,owner),true);
  assert.equal(canAccessRoute(route,inactive),false);
  assert.equal(canAccessRoute(route,null),false);
  for (const role of ["owner","admin","moderator","viewer"]) {
    assert.equal(canAccessRoute(route,{mode:"streamer",data:{account:{role,tab_permissions:["settings"]},streamer:{id:1}}}),false);
  }
  assert.equal(selectApprovedRoute(path,null,owner),null);
  assert.equal(selectApprovedRoute(path,path,owner)?.values.operation,"kick-bot");
  assert.equal(parseDashboardRoute("/streamer/settings/kick-bot"),null);
  assert.equal(routePath("streamer","settings",{settings:"kick"}),"/streamer/settings/kick");
});
