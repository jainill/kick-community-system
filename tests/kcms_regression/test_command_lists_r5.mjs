import assert from "node:assert/strict";
import test from "node:test";
import { commandCategory, commandIntervalSeconds, commandsForTab } from "../../dashboard/src/services/commandLists.ts";
import { publicShopDestination, resolveSiteSurface } from "../../dashboard/src/services/dashboardRoutes.ts";

const entries = [
  {id: 1, timer_minutes:0, timer_seconds:0, enabled:true},
  {id: 2, timer_minutes:1, timer_seconds:60, enabled:true},
  {id: 3, timer_minutes:2, enabled:false},
  {id: 4, timer_minutes:0, timer_seconds:30, enabled:false},
  {id: 5, timer_minutes:2, timer_seconds:0, enabled:false},
  {id: 6, timer_minutes:0, enabled:false},
];
test("each record appears in exactly one list, disabled timers remain timers", () => {
  const custom=commandsForTab(entries,"custom"), timers=commandsForTab(entries,"timers");
  assert.deepEqual(custom.map(x=>x.id),[1,5,6]);
  assert.deepEqual(timers.map(x=>x.id),[2,3,4]);
  assert.deepEqual(commandsForTab(entries,"builtins"),[]);
  assert.equal(new Set([...custom,...timers]).size, entries.length);
  assert.equal(timers[0],entries[1]);
});
test("legacy minutes and explicit seconds, including zero and sub-minute intervals", () => {
  assert.equal(commandIntervalSeconds(entries[2]),120);
  assert.equal(commandIntervalSeconds(entries[3]),30);
  assert.equal(commandIntervalSeconds(entries[4]),0);
  assert.equal(commandCategory({...entries[2],timer_seconds:0}),"custom");
  assert.equal(commandCategory({...entries[0],timer_seconds:90}),"timers");
});
test("legacy shop links hand off to same-origin API path", () => {
  for (const path of ["/shop/my-streamer","/shop/my-streamer/"]) {
    assert.equal(publicShopDestination(path),"/api/shop/my-streamer");
    assert.equal(resolveSiteSurface(path,"?overlay=hunt"),"shop");
  }
});
test("invalid catalog paths remain not found, never an external redirect", () => {
  for (const path of ["/shop","/shop/","/shop//evil","/shop/../platform","/shop/%2f%2fevil","/shop/https://evil","/shop/Mixed","/shop/a/b","/shop/a?b"]) {
    assert.equal(publicShopDestination(path),null,path);
    assert.equal(resolveSiteSurface(path,""),"not-found",path);
  }
});
