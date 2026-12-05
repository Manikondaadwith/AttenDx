// Requires a local Playwright browser, not production services.
// npm run build; npm install --no-save --package-lock=false playwright-core
// ATTENDX_BROWSER_EXECUTABLE=/path/to/chromium node tests/browser/cognitive-intake.mjs
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdir, readFile } from "node:fs/promises";
import { extname, resolve, sep } from "node:path";
import { chromium } from "playwright-core";

const build = resolve(process.env.ATTENDX_BUILD_DIR || "dist");
const screenshots = process.env.ATTENDX_CAPTURE_DIR;
if (screenshots) await mkdir(screenshots,{recursive:true});
await readFile(resolve(build,"index.html")); // fail clearly if missing
const types = {".html":"text/html",".js":"text/javascript",".css":"text/css",".png":"image/png",".svg":"image/svg+xml",".woff":"font/woff",".woff2":"font/woff2"};
const server = createServer(async (req,response)=>{
  try {
    const url = new URL(req.url,"http://127.0.0.1");
    const path = resolve(build,"."+(url.pathname==="/"?"/index.html":url.pathname));
    if (!path.startsWith(build+sep)) {response.writeHead(403).end();return;}
    const content = await readFile(path);
    response.writeHead(200,{"Content-Type":types[extname(path)]||"application/octet-stream"}).end(content);
  } catch { response.writeHead(404).end(); }
});
await new Promise((done,reject)=>{server.once("error",reject);server.listen(0,"127.0.0.1",done);});
const site = `http://127.0.0.1:${server.address().port}`;
let browser;
try {
browser=await chromium.launch({
  ...(process.env.ATTENDX_BROWSER_EXECUTABLE ? {executablePath:process.env.ATTENDX_BROWSER_EXECUTABLE} : {}),
  headless:true,
});
const primary="fixture-analysis";
const current="cognitive-source-a";
const second="cognitive-source-b";
const history=[
 {source_id:current,assessment_date:"2026-12-01",assessment_id:"COG-SELF-A",source_kind:"browser",source_category:"standalone",recorded_age:21,compatibility:"eligible",pdf_available:true,origin_report_ids:[]},
 {source_id:second,assessment_date:"2026-11-22",assessment_id:"ORIGINAL-B",source_kind:"signed",source_category:"verified_import",recorded_age:21,compatibility:"eligible",pdf_available:true,origin_report_ids:["demo-report"]},
];
const collection=(selected=null)=>({session_id:primary,status:"inputs_pending",details:{subject:"self",age:21,sex_male:0},assets:[{modality:"eeg"},{modality:"mri"}],formats:{},history,cognition_compatible:Boolean(selected),can_begin:Boolean(selected),selected_cognitive_source_id:selected,blockers:[],job:null});
const queued={kind:"multimodal",job_id:"test-job",session_id:primary,status:"queued"};
const fixturePdf=(name="signed-cognition.pdf")=>({name,mimeType:"application/pdf",buffer:Buffer.from("%PDF-1.4\nfixture\n%%EOF")});
function deferred(){let resolve;const promise=new Promise(r=>{resolve=r});return {promise,resolve};}
async function pageFor({mode="accept",rowSet=history,already=null}={}){
 const page=await browser.newPage({viewport:{width:390,height:844},acceptDownloads:true,reducedMotion:"reduce"});
 const calls = {verify:0,select:[],begin:[],pdf:[],errors:[]};let selected=already;
 const gate=deferred();const unhandled=[];
 page.on("pageerror",e=>calls.errors.push(e.message));
 await page.addInitScript(()=>localStorage.setItem("attendx-auth-token","fixture-auth"));
 await page.route("**/*",route=>new URL(route.request().url()).origin===site ? route.continue() : route.abort());
 await page.route("**/api/**",async route=>{
  const req=route.request();const url=new URL(req.url());const path=url.pathname;
  assert.equal(url.origin,site);
  const reply=(json,status=200)=>route.fulfill({status,json});
  if(path==="/api/auth/session") return reply({userId:"fixture-owner",name:"Fixture owner",token:"fixture-auth"});
  if(path==="/api/onboarding") return reply({complete:true,profile:{name:"Fixture owner"}});
  if(path==="/api/assessment-sessions") return reply([{session_id:primary,analysis_type:"multimodal",status:"inputs_pending",assets:[]}]);
  if(path==="/api/reports") return reply([]);
  if(path==="/api/amoeba") return reply({turns:[]});
  if(path==="/api/multimodal/"+primary) return reply({...collection(selected),history:rowSet});
  if(path.endsWith("/cognitive-pdf-import")){
   calls.verify++;
   await gate.promise;
   if(mode==="fail" && calls.verify===1) return reply({detail:"The source signature could not be verified."},422);
   if(mode==="legacy") return reply({compatible:false,confirmation_source:"confirm-legacy"});
   selected=second;
   return reply({compatible:true,source_id:second,collection:collection(second)});
  }
  if(path.endsWith("/pdf")){
   calls.pdf.push(path.split("/").at(-2));
   return route.fulfill({contentType:"application/pdf",body:fixturePdf().buffer});
  }
  if(path.includes("/cognitive-history/")){
   const id=path.split("/").at(-1);calls.select.push(id);
   selected=id==="confirm-legacy"?current:id;
   return reply(collection(selected));
  }
  if(path.startsWith("/api/analysis-sessions/")){
   calls.begin.push(url.searchParams.get("expected_source"));
   assert.equal(url.searchParams.get("expected_source"),selected);
   return reply(queued,202);
  }
  if(path==="/api/analysis-jobs/test-job") return reply(queued);
  unhandled.push([path,req.method()]);
  return reply({detail:"Not mocked"},404);
 });
 await page.goto(site+"/?workspace=multimodal&analysis="+primary);
 const button=(name)=>page.getByRole("button",{name,exact:true});
 await page.getByRole("heading",{name:already?"Analysis ready.":"Complete the picture."}).waitFor();
 return {page,button,calls,gate,unhandled};
}
let f=await pageFor();
await f.page.getByRole("button",{name:/Import a report/}).click();
const pdfInput=f.page.locator('input[type=file]');
await pdfInput.setInputFiles(fixturePdf());
await f.page.getByText("signed-cognition.pdf",{exact:true}).waitFor();
await f.page.getByText(/Uploading your PDF|Verifying authenticity and checking compatibility/).waitFor();
assert.equal(f.calls.begin.length,0);
if (screenshots) await f.page.screenshot({path:resolve(screenshots,"cognitive-import-mobile.png")});
f.gate.resolve();
await f.page.getByText(/Cognitive measurements accepted/).waitFor();
await f.page.getByRole("heading",{name:"Your analysis is queued."}).waitFor();
assert.deepEqual(f.calls.begin,[second]);assert.equal(f.calls.verify,1);assert.deepEqual(f.calls.errors,[]);
await f.page.close();

f=await pageFor();
await f.page.getByRole("button",{name:/Use analysis history/i}).click();
await f.page.getByRole("heading",{name:"Choose from Analysis History."}).waitFor();
assert.equal(await f.page.getByRole("radio").count(),2);
assert.equal(await f.page.getByRole("radio",{checked:true}).count(),0);
assert.equal(await f.button("Use Selected Assessment").isDisabled(),true);
assert.deepEqual(f.calls.select,[]);assert.deepEqual(f.calls.begin,[]);
const downloading=f.page.waitForEvent("download");
await f.page.getByRole("button",{name:/Download cognitive PDF for COG-SELF-A/}).click();
await downloading;
assert.deepEqual(f.calls.select,[]);assert.deepEqual(f.calls.begin,[]);assert.deepEqual(f.calls.pdf,[current]);
await f.page.getByRole("radio",{name:/Standalone cognitive assessment/}).check();
assert.deepEqual(f.calls.select,[]);assert.deepEqual(f.calls.begin,[]);
if (screenshots) await f.page.screenshot({path:resolve(screenshots,"cognitive-history-mobile.png"),fullPage:true});
await f.button("Use Selected Assessment").evaluate(button=>{button.click();button.click();});
await f.page.getByRole("heading",{name:"Your analysis is queued."}).waitFor();
assert.deepEqual(f.calls.select,[current]);assert.deepEqual(f.calls.begin,[current]);assert.deepEqual(f.calls.errors,[]);
await f.page.close();

f=await pageFor({mode:"fail"});
await f.page.getByRole("button",{name:/Import a report/}).click();
await f.page.locator('input[type=file]').setInputFiles(fixturePdf("rejected.pdf"));
f.gate.resolve();
await f.page.getByText(/The source signature could not be verified/).waitFor();
assert.deepEqual(f.calls.begin,[]);
await f.page.locator('input[type=file]').setInputFiles(fixturePdf("replacement.pdf"));
await f.page.getByRole("heading",{name:"Your analysis is queued."}).waitFor();
assert.equal(f.calls.verify,2);assert.deepEqual(f.calls.begin,[second]);
await f.page.close();

f=await pageFor();
await f.page.getByRole("button",{name:/Import a report/}).click();
await f.page.locator('input[type=file]').setInputFiles(fixturePdf());
await f.page.getByText(/Uploading your PDF|Verifying authenticity and checking compatibility/).waitFor();
await f.button("Cancel and go back").click();
await f.page.getByRole("heading",{name:"Complete the picture."}).waitFor();
const late = f.page.waitForResponse(response=>response.url().endsWith("/cognitive-pdf-import"));
f.gate.resolve();
await late;
assert.deepEqual(f.calls.begin,[]);
await f.page.close();

for(const confirm of [false,true]){
 f=await pageFor({mode:"legacy"});
 f.page.on("dialog",dialog=>confirm?dialog.accept():dialog.dismiss());
 await f.page.getByRole("button",{name:/Import a report/}).click();
 await f.page.locator('input[type=file]').setInputFiles(fixturePdf());
 f.gate.resolve();
 if(confirm){
  await f.page.getByRole("heading",{name:"Your analysis is queued."}).waitFor();
  assert.deepEqual(f.calls.select,["confirm-legacy"]);assert.deepEqual(f.calls.begin,[current]);
 }else{
  await f.page.getByText(/Confirmation was cancelled/).waitFor();
  assert.deepEqual(f.calls.select,[]);assert.deepEqual(f.calls.begin,[]);
 }
 await f.page.close();
}

f=await pageFor({already:current});
assert.deepEqual(f.calls.begin,[]);
await f.page.reload();
await f.page.getByRole("heading",{name:"Analysis ready."}).waitFor();
await f.button("Choose cognitive source").click();
await f.page.getByRole("button",{name:/Use analysis history/i}).click();
await f.page.getByRole("heading",{name:"Choose from Analysis History."}).waitFor();
assert.equal(await f.page.getByRole("radio",{checked:true}).count(),0);
assert.deepEqual(f.calls.begin,[]);
assert.deepEqual(f.calls.select,[]);
await f.page.close();
console.log("Browser test passed: import, explicit History, passive PDF download, rejection and replacement, cancel, legacy acceptance/dismissal, and saved revisit.");
} finally {
  await browser?.close();
  await new Promise(done=>server.close(done));
}
