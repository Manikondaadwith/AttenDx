import test from 'node:test';
import assert from 'node:assert/strict';
import {classify,makeAssessmentHandler} from '../api/assessment.js';
const route='/api/recording-uploads/'+'a'.repeat(32)+'/chunk-binary/0/4194304';
const env={ATTENDX_HF_TOKEN:'hf_fixture',ATTENDX_GATEWAY_SECRET:'b'.repeat(64)};
function response(){return {headers:{},setHeader(k,v){this.headers[k]=v;},status(n){this.code=n;return this;},json(v){this.value=v;return this;},end(){return this;}};}
function request(body,extra={}){return {url:'/api/assessment?route='+encodeURIComponent(route),method:'POST',headers:{origin:'https://atten-dx.vercel.app',authorization:'Bearer synthetic','content-type':'application/octet-stream',...extra},body};}
test('private binary gateway allowlists paths, preserves exact bytes and rejects invalid or oversized data',async()=>{
  assert.equal(classify('POST',route).kind,'binary');assert.equal(classify('POST',route+'?x=1'),null);assert.equal(classify('GET',route),null);
  let calls=0;const bytes=Buffer.from([0,255,128,10]);
  const handler=makeAssessmentHandler(async(url,options)=>{calls++;assert(url.endsWith(route));assert.deepEqual(options.body,bytes);assert.equal(options.headers['Content-Type'],'application/octet-stream');assert.equal(options.headers['X-Attendx-Session'],'Bearer synthetic');assert.equal(options.headers.Authorization,'Bearer hf_fixture');return new Response(JSON.stringify({offset:4194304,length:4}),{headers:{'content-type':'application/json'}});},env);
  let res=response();await handler(request(bytes),res);assert.equal(res.code,200);assert.equal(calls,1);
  for(const [req,code] of [[request(Buffer.alloc(4194305)),413],[request('invalid'),400],[request(bytes,{'content-type':'application/json'}),415],[request(bytes,{origin:'https://evil.invalid'}),403],[request(bytes,{authorization:''}),401]]){res=response();await handler(req,res);assert.equal(res.code,code);}
  assert.equal(calls,1);
});

test('account deletion forwards only authenticated, same-origin JSON and leaves scientific shortcuts blocked',async()=>{
  const path='/api/account/delete';
  assert.equal(classify('POST',path).kind,'json');assert.equal(classify('GET',path),null);assert.equal(classify('POST',path+'?x=1'),null);
  assert.equal(classify('POST','/api/uploads/eeg').blocked,true);
  let calls=0;const handler=makeAssessmentHandler(async(url,options)=>{calls++;assert(url.endsWith(path));assert.deepEqual(JSON.parse(options.body),{password:'fixture-only'});assert.equal(options.headers['X-Attendx-Session'],'Bearer synthetic');return new Response(JSON.stringify({deleted:true}),{headers:{'content-type':'application/json'}});},env);
  const req={url:'/api/assessment?route='+encodeURIComponent(path),method:'POST',headers:{origin:'https://atten-dx.vercel.app',authorization:'Bearer synthetic','content-type':'application/json'},body:{password:'fixture-only'}};
  let res=response();await handler(req,res);assert.equal(res.code,200);assert.equal(calls,1);
  for(const [key,value,code] of [['authorization','',401],['origin','https://evil.invalid',403],['content-type','text/plain',415]]){res=response();await handler({...req,headers:{...req.headers,[key]:value}},res);assert.equal(res.code,code);}
  assert.equal(calls,1);
});
