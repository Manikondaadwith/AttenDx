import test from 'node:test';
import assert from 'node:assert/strict';
import {uploadVercelRecording} from './api.js';

const chunk=2097152;
async function simulate(parallel) {
  const oldFetch=globalThis.fetch, oldStorage=globalThis.localStorage;
  const primary=new File([new Uint8Array(chunk*3+7).fill(23)],'fixture_eeg.set');
  const side=new File(['test'],'fixture_channels.tsv');
  const total=primary.size+side.size;
  let active=0, peak=0, finished=false, cancelled=false, sent=0;
  const ranges=new Set(), progress=[];
  globalThis.localStorage={getItem:()=> 'synthetic-session'};
  globalThis.fetch=async (url,options)=>{
    const path=new URL(url,'https://example.invalid').searchParams.get('route');
    const json=options.body?JSON.parse(options.body):null;
    const response=value=>new Response(JSON.stringify(value),{status:200,headers:{'content-type':'application/json'}});
    if(path.endsWith('/start')){
      assert.equal(json.parallel_chunks,true);
      return response({upload_id:'a'.repeat(32),chunk_bytes:chunk,parallel_chunks:parallel});
    }
    if(path.endsWith('/chunk')){
      assert(!finished);active++;peak=Math.max(peak,active);
      const bytes=Buffer.from(json.data,'base64');
      await new Promise(resolve=>setTimeout(resolve,json.offset===0?20:1));
      active--;
      const key=`${json.file_index}:${json.offset}`;
      assert(!ranges.has(key));ranges.add(key);sent+=bytes.length;
      return response(parallel?{offset:json.offset,length:bytes.length,received:sent}:{received:json.offset+bytes.length});
    }
    if(path.endsWith('/finish')){assert.equal(active,0);assert.equal(sent,total);finished=true;return response({state:'checking'});}
    if(path.endsWith('/status'))return response({state:'complete',result:{validation_status:'passed'},timings:{validating:1}});
    if(path.endsWith('/cancel')){cancelled=true;return response({state:'cancelled'});}
    throw Error('unexpected route '+path);
  };
  try {
    const result=await uploadVercelRecording('eeg',primary,'assessment',p=>progress.push(p),{companions:[side]}).promise;
    assert.equal(result.validation_status,'passed');assert(finished);assert(!cancelled);
    assert.equal(ranges.size,5);assert.equal(progress.at(-1),100);
    assert(progress.every((p,i)=>i===0||p>=progress[i-1]));
    assert.equal(peak,parallel?3:1);
  } finally {globalThis.fetch=oldFetch;if(oldStorage===undefined)delete globalThis.localStorage;else globalThis.localStorage=oldStorage;}
}
test('parallel recording lanes wait for every acknowledgement and preserve progress',()=>simulate(true));
test('older upload server automatically uses sequential transfer',()=>simulate(false));


test('negotiated binary upload sends unchanged Blob bytes without Base64 and waits for all ranges',async()=>{
  const oldFetch=globalThis.fetch,oldStorage=globalThis.localStorage;
  const size=4194304,primary=new File([new Uint8Array(size+3).fill(177)],'sample_eeg.set'),side=new File([new Uint8Array([9,8,7])],'sample_channels.tsv');
  const files=[primary,side],ranges=new Set();let peak=0,active=0;
  globalThis.localStorage={getItem:()=> 'session'};
  const response=value=>new Response(JSON.stringify(value),{headers:{'content-type':'application/json'}});
  globalThis.fetch=async(url,options)=>{
    const path=new URL(url,'https://example.invalid').searchParams.get('route');
    if(path.endsWith('/start')){const body=JSON.parse(options.body);assert.equal(body.binary_chunks,true);assert.equal(body.chunk_bytes,size);return response({upload_id:'b'.repeat(32),chunk_bytes:size,parallel_chunks:true,binary_chunks:true});}
    if(path.includes('/chunk-binary/')){
      const [i,offset]=path.split('/').slice(-2).map(Number);assert.equal(options.headers['Content-Type'],'application/octet-stream');assert(options.body instanceof Blob);
      active++;peak=Math.max(peak,active);const actual=new Uint8Array(await options.body.arrayBuffer()),expected=new Uint8Array(await files[i].slice(offset,offset+size).arrayBuffer());assert.deepEqual(actual,expected);
      await new Promise(r=>setTimeout(r,offset===0?20:1));active--;ranges.add(`${i}:${offset}`);return response({offset,length:actual.length});
    }
    if(path.endsWith('/finish')){assert.equal(active,0);assert.equal(ranges.size,3);return response({state:'checking'});}
    if(path.endsWith('/status'))return response({state:'complete',result:{validation_status:'passed'}});
    throw Error(path);
  };
  try{assert.equal((await uploadVercelRecording('eeg',primary,'session',()=>{},{companions:[side]}).promise).validation_status,'passed');assert.equal(peak,3);}finally{globalThis.fetch=oldFetch;if(oldStorage===undefined)delete globalThis.localStorage;else globalThis.localStorage=oldStorage;}
});
