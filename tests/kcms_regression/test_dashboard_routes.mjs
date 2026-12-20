import assert from 'node:assert/strict';
import test from 'node:test';
import { ROUTES, parseDashboardRoute, routePath, routeMode, canAccessRoute, firstRoute, isWorkspaceLanding, selectApprovedRoute } from '../../dashboard/src/services/dashboardRoutes.ts';
const streamer = (role='moderator', tabs=[]) => ({mode:'streamer',data:{account:{id:1,role,tab_permissions:tabs},streamer:{id:8}}});
const platform = {mode:'platform',data:{id:1,is_active:true}};
const owner = streamer('owner',ROUTES.filter(r=>r.mode==='streamer').map(r=>r.page));
const allPaths=[];
for(const d of ROUTES){
 let variants=[{}];
 for(const [key,values] of d.dimensions)variants=variants.flatMap(v=>values.map(value=>({...v,[key]:value})));
 for(const values of variants)allPaths.push({d,values,path:routePath(d.mode,d.page,values)});
}
test('all page and tab combinations round trip to unique URLs',()=>{
 assert.equal(new Set(allPaths.map(x=>x.path)).size,allPaths.length);
 for(const {d,values,path} of allPaths){const parsed=parseDashboardRoute(path);assert.equal(parsed.definition,d);assert.deepEqual(parsed.values,values);}
 assert.equal(ROUTES.length,26);
});
test('base aliases, nested defaults and separate security groups',()=>{
 assert.deepEqual(parseDashboardRoute('/streamer/commands').values,{commands:'builtins'});
 assert.deepEqual(parseDashboardRoute('/platform/security-center/sessions').values,{security:'sessions',operation:'alerts'});
 assert.deepEqual(parseDashboardRoute('/platform/security-center/sessions/audit').values,{security:'sessions',operation:'audit'});
 assert.deepEqual(parseDashboardRoute('/streamer/predictions/highest-x').values,{category:'highest-x'});
});
test('unknown, malformed, external and API URLs are not dashboard routes',()=>{
 for(const path of ['/','/streamer/login','/platform/auth/me','/api/streamer/overview','/streamer/settings/unknown','/streamer/commands//timers','/platform/security-center/security/health','//platform/overview','/streamer/%2e%2e','https://example.com/streamer/overview','/streamer/settings/backup/extra'])assert.equal(parseDashboardRoute(path),null,path);
});
test('no unauthenticated access or cross-workspace access',()=>{
 for(const {d,path} of allPaths){const r=parseDashboardRoute(path);assert.equal(canAccessRoute(r,null),false);assert.equal(canAccessRoute(r,d.mode==='streamer'?platform:owner),false);assert.equal(canAccessRoute(r,d.mode==='streamer'?owner:platform),true);}
});
test('all delegated routes require effective backend grants for admin and moderator',()=>{
 for(const role of ['admin','moderator'])for(const {d,path,values} of allPaths.filter(x=>x.d.mode==='streamer')){
 const r=parseDashboardRoute(path);assert.equal(canAccessRoute(r,streamer(role,[])),false,path);
 assert.equal(canAccessRoute(r,streamer(role,[d.page])),!d.ownerOnly&&values.settings!=='backup',path);
 }
});
test('owner also respects platform-disabled grants; owner-only sections stay owner-only',()=>{
 assert.equal(canAccessRoute(parseDashboardRoute('/streamer/giveaways/history'),streamer('owner',['overview'])),false);
 for(const path of ['/streamer/team','/streamer/obs-overlays','/streamer/settings/backup']){
 assert.equal(canAccessRoute(parseDashboardRoute(path),streamer('moderator',['team','obs-overlays','settings'])),false);
 assert.equal(canAccessRoute(parseDashboardRoute(path),owner),true);}
});
test('invalid account shapes, viewers and inactive platform sessions fail closed',()=>{
 assert.equal(canAccessRoute(parseDashboardRoute('/streamer/overview'),streamer('viewer',['overview'])),false);
 assert.equal(canAccessRoute(parseDashboardRoute('/streamer/overview'),{mode:'streamer',data:{account:{role:'owner',tab_permissions:['overview']}}}),false);
 assert.equal(canAccessRoute(parseDashboardRoute('/platform/overview'),{mode:'platform',data:{id:1,is_active:false}}),false);
});
test('new pages wait for approval; same-page tab keeps last authorized display',()=>{
 assert.equal(selectApprovedRoute('/streamer/commands/timers',null,owner),null);
 assert.equal(selectApprovedRoute('/streamer/commands/timers','/streamer/overview',owner),null);
 assert.equal(selectApprovedRoute('/streamer/commands/timers','/streamer/commands/custom',owner).values.commands,'custom');
 assert.equal(selectApprovedRoute('/streamer/commands/timers','/streamer/commands/timers',owner).values.commands,'timers');
 assert.equal(selectApprovedRoute('/streamer/settings/backup','/streamer/settings/profile',streamer('moderator',['settings'])),null);
 assert.equal(selectApprovedRoute('/streamer/commands/timers','/streamer/commands/custom',streamer('moderator',['overview'])),null);
 assert.equal(selectApprovedRoute('/platform/overview','/platform/overview',owner),null);
});
test('landing destinations preserve previous first-granted-page priority',()=>{
 assert.equal(firstRoute(platform),'/platform/overview');assert.equal(firstRoute(owner),'/streamer/overview');
 assert.equal(firstRoute(streamer('moderator',['points-shop','slot-queue'])),'/streamer/slot-queue/pending');
 assert.equal(firstRoute(streamer()),'/streamer/unavailable');
 assert.equal(isWorkspaceLanding('/streamer/login','streamer'),true);assert.equal(isWorkspaceLanding('/platform/login','streamer'),false);
 assert.equal(routeMode('/platform/overview'),'platform');assert.equal(routeMode('/platform-other/overview'),null);
});
console.log(`${ROUTES.length} dashboard pages, ${allPaths.length} canonical page/tab combinations`);

test('service management is a platform-only canonical control center tab',()=>{
 const r=parseDashboardRoute('/platform/control-center/services');
 assert.equal(r.definition.page,'owner-control');assert.equal(r.values.operation,'services');
 assert.equal(canAccessRoute(r,platform),true);assert.equal(canAccessRoute(r,owner),false);assert.equal(canAccessRoute(r,null),false);
 assert.equal(parseDashboardRoute('/streamer/control-center/services'),null);
});
