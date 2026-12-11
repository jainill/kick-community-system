import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {overlayPollDelay} from '../../dashboard/src/components/obsPolling.ts';

test('normal OBS feeds reduce routine requests and empty sessions slow down',()=>{
 for(const kind of ['queue','hunt','tournament','prediction','leaderboard']){
  assert.equal(overlayPollDelay(kind),5000);assert.equal(overlayPollDelay(kind,0,true),10000);
 }
});
test('giveaway refresh remains fast even before a draw',()=>{
 assert.equal(overlayPollDelay('giveaway'),1500);assert.equal(overlayPollDelay('giveaway',0,true),1500);
});
test('retry backs off to a bounded interval and returns to normal on success',()=>{
 assert.deepEqual([1,2,3,4,5,20].map(n=>overlayPollDelay('queue',n)),[5000,10000,20000,40000,60000,60000]);
 assert.equal(overlayPollDelay('giveaway',0),1500);
});
test('private source URL and saved canvas sizing remain distinct from draft dimensions',()=>{
 const text=readFileSync(new URL('../../dashboard/src/components/ObsOverlays.tsx',import.meta.url),'utf8');
 assert.match(text,/const outputSize=savedStyle\?\?draft.style/);
 assert.match(text,/Width to \{outputSize.width\} px and Height to \{outputSize.height\} px/);
 assert.ok(text.includes('Authorization:`Bearer ${token}`'));
 assert.match(text,/credentials:'omit',cache:'no-store'/);
 assert.match(text,/window.location.origin\+"\/"/);
});
