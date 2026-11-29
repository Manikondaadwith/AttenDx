import test from 'node:test';
import assert from 'node:assert/strict';
import {getMultimodal,cachedMultimodal,freshMultimodal,rememberMultimodal,clearReportCache,getAnalysisReport} from './participantRepository.js';
test('shared collection prefetch is deduplicated; newer mutation wins and another account sees no cached data',async()=>{
  let token='session-a',resolve,requests=0;const oldFetch=globalThis.fetch,oldWindow=globalThis.window,oldStorage=globalThis.localStorage;
  globalThis.window={location:{origin:'https://example.invalid'}};globalThis.localStorage={getItem:()=>token};
  globalThis.fetch=async()=>{requests++;return await new Promise(r=>resolve=r);};
  try{
    const a=getMultimodal('s'),b=getMultimodal('s');assert.equal(a,b);assert.equal(requests,1);
    rememberMultimodal({session_id:'s',revision:2},token,false);resolve(new Response(JSON.stringify({session_id:'s',revision:1})));
    await assert.rejects(a,{name:'AbortError'});assert.equal(cachedMultimodal('s').revision,2);assert.equal(freshMultimodal('s'),null);
    token='session-b';assert.equal(cachedMultimodal('s'),null);rememberMultimodal({session_id:'s',revision:9},'session-a');assert.equal(cachedMultimodal('s'),null);
  }finally{clearReportCache();globalThis.fetch=oldFetch;if(oldWindow===undefined)delete globalThis.window;else globalThis.window=oldWindow;if(oldStorage===undefined)delete globalThis.localStorage;else globalThis.localStorage=oldStorage;}
});
