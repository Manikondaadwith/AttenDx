import test from "node:test";
import assert from "node:assert/strict";
import {getReportVisual,clearReportCache} from "./participantRepository.js";

test("visual summaries share one request, are account-scoped, and cancelled callers cannot update their view",async()=>{
 let token="a", calls=0, finish;const oldFetch=globalThis.fetch,oldWindow=globalThis.window,oldStorage=globalThis.localStorage;
 globalThis.window={location:{origin:"https://example.invalid"}};globalThis.localStorage={getItem:()=>token};
 globalThis.fetch=()=>{calls++;return new Promise(resolve=>finish=resolve);};
 try{
  const ctl=new AbortController();const first=getReportVisual("r",{kind:"eeg"},ctl.signal);const second=getReportVisual("r",{kind:"eeg"});
  assert.equal(calls,1);ctl.abort();await assert.rejects(first,{name:"AbortError"});finish(new Response(JSON.stringify({summary:{EC:{}}})));assert.deepEqual(await second,{summary:{EC:{}}});
  assert.deepEqual(await getReportVisual("r",{kind:"eeg"}),{summary:{EC:{}}});assert.equal(calls,1);
  token="b";const third=getReportVisual("r",{kind:"eeg"});assert.equal(calls,2);clearReportCache();finish(new Response(JSON.stringify({summary:{EO:{}}})));await assert.rejects(third,{name:"AbortError"});
  const fourth=getReportVisual("r",{kind:"eeg"});assert.equal(calls,3);finish(new Response(JSON.stringify({detail:"not found"}),{status:404}));await assert.rejects(fourth,/not found/);
  const retry=getReportVisual("r",{kind:"eeg"});assert.equal(calls,4);finish(new Response(JSON.stringify({summary:{}})));await retry;
 }finally{clearReportCache();globalThis.fetch=oldFetch;if(oldWindow===undefined)delete globalThis.window;else globalThis.window=oldWindow;if(oldStorage===undefined)delete globalThis.localStorage;else globalThis.localStorage=oldStorage;}
});
