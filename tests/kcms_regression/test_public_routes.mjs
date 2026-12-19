import assert from "node:assert/strict";
import test from "node:test";
import { ROUTES, resolveSiteSurface, routePath } from "../../dashboard/src/services/dashboardRoutes.ts";

test("public pages remain public with optional trailing slash", () => {
  for (const path of ["/", "/features", "/privacy", "/terms", "/features/", "/privacy/", "/terms/"]) {
    assert.equal(resolveSiteSurface(path, "?unrelated=1"), "public", path);
  }
});

test("both login routes, workspace landing and unavailable routes remain valid", () => {
  for (const mode of ["streamer", "platform"]) {
    for (const suffix of ["", "/", "/login", "/login/", "/unavailable", "/unavailable/"]) {
      assert.equal(resolveSiteSurface("/" + mode + suffix, ""), "dashboard");
    }
  }
});

test("all canonical dashboard pages and tabs still dispatch through auth", () => {
  for (const definition of ROUTES) {
    let values = [{}];
    for (const [key, choices] of definition.dimensions) {
      values = values.flatMap(v => choices.map(choice => ({ ...v, [key]: choice })));
    }
    for (const variant of values) {
      const path = routePath(definition.mode, definition.page, variant);
      assert.equal(resolveSiteSurface(path, ""), "dashboard", path);
      assert.equal(resolveSiteSurface(path + "/", ""), "dashboard", path);
      assert.equal(resolveSiteSurface(path, "", definition.mode), "dashboard", path);
    }
  }
});

test("unknown paths do not become dashboard logins, even with overlay query", () => {
  for (const path of ["/nonsense", "/login/extra", "/platform/nonsense", "/streamer/settings/nope",
    "/platform/settings/kick-bot/extra", "/features extra", "/api/unknown", "/STREAMER/login",
    "//", "/streamer//login", "/streamer/login/extra", "/streamer/%2Flogin"]) {
    for (const query of ["", "?overlay=hunt&token=opaque", "?kcms-overlay=1.1"]) {
      assert.equal(resolveSiteSurface(path, query), "not-found", path + query);
    }
  }
});

test("both existing generated root OBS formats and fixed surfaces stay supported", () => {
  assert.equal(resolveSiteSurface("/", "?kcms-overlay=1.2"), "dashboard");
  assert.equal(resolveSiteSurface("/", "?overlay=hunt&token=opaque"), "dashboard");
  assert.equal(resolveSiteSurface("/", "?overlay=tournament&token=opaque"), "dashboard");
  for (const mode of ["streamer", "platform"]) {
    assert.equal(resolveSiteSurface("/", "", mode), "dashboard");
    assert.equal(resolveSiteSurface("/" + mode + "/login", "", mode), "dashboard");
    assert.equal(resolveSiteSurface("/nonsense", "", mode), "not-found");
    assert.equal(resolveSiteSurface("/" + (mode === "streamer" ? "platform" : "streamer") + "/login", "", mode), "not-found");
  }
});
