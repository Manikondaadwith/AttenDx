// Requires a local Playwright browser, not production services.
// npm run build; npm install --no-save --package-lock=false playwright-core
// ATTENDX_BROWSER_EXECUTABLE=/path/to/chromium node tests/browser/report-email-ui.mjs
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

let enabled = true;
const assessment = "fixture-assessment";
const jobID = "fixture-job";
let processing = "delayed";
let sessionExpired = true;
const requests = [];
const page=await browser.newPage({viewport:{width:390,height:844},reducedMotion:"reduce"});
await page.addInitScript(()=>{
  localStorage.setItem("attendx-auth-token","fixture-auth");
  if (!sessionStorage.getItem("fixture-initialized")) {
    // Historical per-browser opt-out must be migrated, not reset to default-on.
    localStorage.setItem("attendx-auto-report-email:fixture-owner","off");
    sessionStorage.setItem("fixture-initialized","true");
  }
});
await page.route("**/*",route=>new URL(route.request().url()).origin===site ? route.continue() : route.abort());
await page.route("**/api/**",async route=>{
  const req=route.request(), path=new URL(req.url()).pathname;
  const reply=(json,status=200)=>route.fulfill({status,json});
  const job={kind:"multimodal",job_id:jobID,session_id:assessment,status:"running",phase:"preprocessing_mri",processing_status:processing};
  if(path==="/api/auth/session") return reply({userId:"fixture-owner",name:"Fixture owner",token:"fixture-auth"});
  if(path==="/api/auth/signin"){sessionExpired=false;return reply({userId:"fixture-owner",name:"Fixture owner",token:"fixture-new-auth"});}
  if(path==="/api/auth/assessment-email-preference"){
    if(req.method()==="PUT"){
      const body=req.postDataJSON();requests.push(body);enabled=body.enabled;
    }
    return reply({enabled});
  }
  if(path==="/api/onboarding") return reply({complete:true,profile:{name:"Fixture owner"}});
  if(path==="/api/assessment-sessions") return reply([{session_id:assessment,analysis_type:"multimodal",status:"inputs_pending",assets:[],analysis_job:job}]);
  if(path==="/api/reports") return reply([]);
  if(path==="/api/analysis-jobs/"+jobID) return sessionExpired ? reply({detail:"Sign in required."},401) : reply(job);
  if(path==="/api/multimodal/"+assessment) return reply({session_id:assessment,status:"inputs_pending",details:{subject:"self",age:21,sex_male:0},assets:[{modality:"eeg"},{modality:"mri"}],formats:{},history:[],cognition_compatible:true,can_begin:false,blockers:[],job});
  if(path==="/api/amoeba") return reply({turns:[]});
  return reply({detail:"Not mocked"},404);
});
await page.goto(site+"/?analysis-job="+jobID);
await page.getByLabel("Email address").waitFor();
assert.equal(new URL(page.url()).searchParams.get("analysis-job"),jobID);
await page.getByLabel("Email address").fill("fixture@example.test");
await page.getByLabel("Password",{exact:true}).fill("synthetic-password");
await page.getByRole("button",{name:"Sign in",exact:true}).click();
await page.getByRole("heading",{name:"Analysis delayed"}).waitFor();
assert.equal(await page.getByText(/isn.t marked failed/).count(),1);
processing="interrupted";
await page.getByRole("heading",{name:"Analysis interrupted"}).waitFor();
assert.equal(await page.getByText(/stopped reporting progress/).count(),1);
processing="processing";
await page.getByRole("heading",{name:"Preparing the MRI scan."}).waitFor();
assert.equal(await page.getByText(/isn.t marked failed/).count(),0);

await page.getByRole("button",{name:"Account menu"}).click();
await page.getByRole("button",{name:"Account settings"}).click();
const preference = page.getByRole("checkbox",{name:"Send assessment emails"});
await preference.waitFor();
assert.equal(await preference.isChecked(),false);
assert.deepEqual(requests,[{enabled:false,migrate_legacy:true}]);
assert.equal(await page.evaluate(()=>localStorage.getItem("attendx-auto-report-email:fixture-owner")),null);
await preference.click();
await page.waitForFunction(()=>document.querySelector('input[type="checkbox"]:checked') && !document.querySelector('input[type="checkbox"]:checked').disabled);
assert.deepEqual(requests,[{enabled:false,migrate_legacy:true},{enabled:true}]);
await preference.click();
await page.waitForFunction(()=>document.querySelector('input[type="checkbox"]') && !document.querySelector('input[type="checkbox"]').disabled);
assert.deepEqual(requests,[{enabled:false,migrate_legacy:true},{enabled:true},{enabled:false}]);
console.log("Browser test passed: sign-in return to the internal status link, delayed/interrupted/active MRI transitions, legacy opt-out migration, and explicit account preference writes.");
} finally {
  await browser?.close();
  await new Promise(done=>server.close(done));
}
