import assert from 'node:assert/strict';
import { test } from 'node:test';
import { check } from './worker.mjs';
const now = Date.parse('2026-12-30T07:20:00Z');
const base = 'https://api.github.com/repos/ajiousama/himitsu';
function fixture(opts = {}) {
  let calls = [], posts = 0, statusReads = 0;
  let data = new Map(opts.last ? [['last_attempt', opts.last]] : []);
  const storage = { get: async k => data.get(k), put: async (k,v) => { data.set(k,v); } };
  const json = body => new Response(JSON.stringify(body), {status:200,headers: {'content-type':'application/json'}});
  const fetcher = async (u, req) => {
    assert.ok(u.startsWith(base+'/'));
    assert.equal(req.headers.Authorization, 'Bearer test-token');
    calls.push([u,req.method??'GET']);
    if (u.includes('/contents/')) {
      statusReads++;
      if (opts.statusError) return new Response('',{status:opts.statusError});
      return json({ generated_at: opts.generated ?? new Date(now - (opts.fresh || (opts.refreshDuringCheck && statusReads>1) ? 1: 20)*60000).toISOString() });
    }
    if (u.includes('/dispatches')) {
      posts++;
      assert.deepEqual(JSON.parse(req.body), {ref:'main'});
      return new Response(null,{status:opts.postError??204});
    }
    const status = new URL(u).searchParams.get('status');
    const active = status === opts.active || (opts.activeOnRecheck === status && calls.filter(([x])=>x===u).length>1);
    return json({ total_count: active?1:0, workflow_runs: active?[{status}]: (!status && opts.recent ? [{status:'completed',created_at:new Date(now-60000).toISOString()}]:[]) });
  };
  return { run:()=>check({fetcher,token:'test-token',storage,clock:()=>now}),posts:()=>posts,calls,data };
}
test('fresh: catalogue only',async()=>{const f=fixture({fresh:true});assert.equal(await f.run(),'fresh');assert.equal(f.calls.length,1);assert.equal(f.posts(),0)});
for(const active of ['queued','in_progress','waiting','requested','pending']) {
  test('skip '+active,async()=>{const f=fixture({active});assert.equal(await f.run(),'active');assert.equal(f.posts(),0)});
}
test('stale and stopped: one dispatch, cooldown suppresses next',async()=>{const f=fixture();assert.equal(await f.run(),'dispatched');assert.equal(await f.run(),'dispatch-cooldown');assert.equal(f.posts(),1)});
test('recent completed run: wait',async()=>{const f=fixture({recent:true});assert.equal(await f.run(),'recent-run');assert.equal(f.posts(),0)});
test('catalogue refreshed during check: skip',async()=>{const f=fixture({refreshDuringCheck:true});assert.equal(await f.run(),'fresh');assert.equal(f.posts(),0)});
test('run appears during check: skip',async()=>{const f=fixture({activeOnRecheck:'queued'});assert.equal(await f.run(),'active');assert.equal(f.posts(),0)});
test('bad timestamp stops safely',async()=>{const f=fixture({generated:'garbage'});await assert.rejects(f.run());assert.equal(f.posts(),0)});
test('API failure stops safely',async()=>{const f=fixture({statusError:403});await assert.rejects(f.run());assert.equal(f.posts(),0)});
test('unconfirmed dispatch blocks retry during cooldown',async()=>{const f=fixture({postError:503});await assert.rejects(f.run());assert.equal(await f.run(),'dispatch-cooldown');assert.equal(f.posts(),1)});
test('single instance serializes overlap',async()=>{
  const {WatchdogLock}=await import('./worker.mjs');
  const oldFetch=globalThis.fetch;
  let release;
  const gate=new Promise(r=>{release=r});
  let requests=0;
  globalThis.fetch=async()=>{requests++;await gate;return new Response(JSON.stringify({generated_at:new Date(Date.now()).toISOString()}),{status:200})};
  try {
    const lock=new WatchdogLock({storage:{get:async()=>null,put:async()=>{}}},{GITHUB_TOKEN:'test-token'});
    const first=lock.fetch(new Request('https://internal.invalid/check',{method:'POST'}));
    const second=await lock.fetch(new Request('https://internal.invalid/check',{method:'POST'}));
    assert.equal(await second.text(),'already-checking');
    release();
    assert.equal(await (await first).text(),'fresh');
    assert.equal(requests,1);
  }finally{globalThis.fetch=oldFetch;release()}
});
