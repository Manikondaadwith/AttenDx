import assert from "node:assert/strict";
import test from "node:test";
import { createWorkspaceAnalysis, getAssessmentEmailPreference, setAssessmentEmailPreference } from "./participantRepository.js";

test("authenticated preference writes distinguish legacy migration from explicit opt-in/out", async context => {
  const globals = {
    window: {location:{origin:"http://localhost"}},
    localStorage: {getItem:()=> "owned-token"},
  };
  const keys = Object.keys(globals);
  const previous=Object.fromEntries(keys.map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]));
  context.after(()=>{for(const key of keys){
    if(previous[key]) Object.defineProperty(globalThis,key,previous[key]); else delete globalThis[key];
  }});
  for (const [key,value] of Object.entries(globals)) Object.defineProperty(globalThis,key,{configurable:true,value});
  const requests=[];
  context.mock.method(globalThis,"fetch",async (path,options)=>{
    requests.push([path,options.method||"GET",options.body&&JSON.parse(options.body),options.headers.get("Authorization")]);
    return Response.json({enabled:true});
  });
  await getAssessmentEmailPreference();
  await setAssessmentEmailPreference(false,true);
  await setAssessmentEmailPreference(false);
  await setAssessmentEmailPreference(true);
  assert.deepEqual(requests.map(([path,method,body,auth])=>[path.split("/").at(-1),method,body,auth]),[
    ["assessment-email-preference","GET",undefined,"Bearer owned-token"],
    ["assessment-email-preference","PUT",{enabled:false,migrate_legacy:true},"Bearer owned-token"],
    ["assessment-email-preference","PUT",{enabled:false},"Bearer owned-token"],
    ["assessment-email-preference","PUT",{enabled:true},"Bearer owned-token"],
  ]);
  await createWorkspaceAnalysis("cognitive",true,22);
  await createWorkspaceAnalysis("cognitive",true,22,false,{pdfEmailAuthorized:true});
  assert.equal(requests[4][2].auto_report_email,true);
  assert.equal(requests[4][2].pdf_email_authorized,undefined);
  assert.equal(requests[5][2].auto_report_email,false);
  assert.equal(requests[5][2].pdf_email_authorized,undefined);
  await createWorkspaceAnalysis("cognitive",true,22,true,{pdfEmailAuthorized:true});
  assert.equal(requests[6][2].pdf_email_authorized,true);
  await createWorkspaceAnalysis("cognitive",true,14,true,{pdfEmailAuthorized:true});
  assert.equal(requests[7][2].pdf_email_authorized,true); // A request only; the server checks independent authorization.
});
