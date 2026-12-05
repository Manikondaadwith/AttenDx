import assert from "node:assert/strict";
import test from "node:test";
import { verifyCognitivePdf } from "./participantRepository.js";

const pdf = (name = "fixture.pdf", content = "%PDF-1.4", size = content.length) => ({
  name, size, slice: () => ({text: async () => content.slice(0, 5)}),
});

function fixture(context, respond) {
  const original = Object.fromEntries(["window","localStorage","XMLHttpRequest","FileReader"].map(name=>[name,Object.getOwnPropertyDescriptor(globalThis,name)]));
  const requestLog = [];
  let token = "fixture-session";
  const restore = () => { for (const [name, descriptor] of Object.entries(original)) {
    if (descriptor) Object.defineProperty(globalThis, name, descriptor); else delete globalThis[name];
  } };
  context.after(restore);
  const globals = {
    window:{location:{origin:"http://localhost"}},
    localStorage:{getItem:()=>token},
    FileReader: class {
      readAsDataURL() {this.result="data:application/pdf;base64,JVBERi0xLjQ="; queueMicrotask(()=>this.onload());}
      abort() {this.onabort();}
    },
    XMLHttpRequest: class {
      upload = {};
      headers = {};
      open(method,path){this.method=method;this.path=path;}
      setRequestHeader(name,value){this.headers[name]=value;}
      send(body){requestLog.push({body,path:this.path,headers:this.headers,method:this.method});queueMicrotask(()=>{this.upload.onload();respond(this);});}
      abort(){this.onabort();}
    },
  };
  for (const [name,value] of Object.entries(globals)) Object.defineProperty(globalThis,name,{configurable:true,value});
  return { requestLog, changeAccount:()=>{token="other-account";} };
}

test("the upload rejects invalid or oversized PDFs without a network request", async context => {
  const logs = fixture(context, () => assert.fail("upload called"));
  for (const [file,reason] of [[pdf("text.pdf","wrong"),/valid AttenDx PDF/],[pdf("wrong.txt"),/valid AttenDx PDF/],[pdf("too-large.pdf","%PDF-",2097153),/no larger/]]) {
    await assert.rejects(verifyCognitivePdf("analysis", file), reason);
  }
  assert.equal(logs.requestLog.length,0);
});

test("upload reports reading, real upload and post-upload verification and retains an owned result", async context => {
  const logs = fixture(context,xhr=>{
    xhr.status=200;xhr.responseText=JSON.stringify({compatible:true,source_id:"owned-source"});xhr.onload();
  });
  const phases=[];
  const response=await verifyCognitivePdf("analysis",pdf(),{onPhase:value=>phases.push(value)});
  assert.deepEqual(phases,["reading","uploading","verifying"]);
  assert.equal(response.source_id,"owned-source");
  assert.equal(logs.requestLog[0].path,"/api/multimodal/analysis/cognitive-pdf-import");
  assert.equal(logs.requestLog[0].headers.Authorization,"Bearer fixture-session");
});

test("server rejection reasons, timeouts, network errors and auth expiration are not acceptance", async context => {
  let mode=0;
  fixture(context,xhr=>{
    if(mode===0){xhr.status=422;xhr.responseText=JSON.stringify({detail:"The recording hash does not match."});xhr.onload();}
    if(mode===1)xhr.ontimeout();
    if(mode===2)xhr.onerror();
    if(mode===3){xhr.status=401;xhr.responseText=JSON.stringify({detail:"Sign in required"});xhr.onload();}
  });
  await assert.rejects(verifyCognitivePdf("analysis",pdf()),/recording hash does not match/);
  mode++;await assert.rejects(verifyCognitivePdf("analysis",pdf()),{name:"TimeoutError"});
  mode++;await assert.rejects(verifyCognitivePdf("analysis",pdf()),/Could not reach/);
  mode++;await assert.rejects(verifyCognitivePdf("analysis",pdf()),{status:401});
});

test("explicit cancellation and account switch suppress responses", async context => {
  const control = new AbortController();
  let mode=0;
  const support=fixture(context,xhr=>{
    if(mode===0){control.abort();return;}
    support.changeAccount();xhr.status=200;xhr.responseText=JSON.stringify({compatible:true});xhr.onload();
  });
  await assert.rejects(verifyCognitivePdf("analysis",pdf(),{signal:control.signal}),{name:"AbortError"});
  mode++;await assert.rejects(verifyCognitivePdf("analysis",pdf()),{name:"AbortError"});
});
