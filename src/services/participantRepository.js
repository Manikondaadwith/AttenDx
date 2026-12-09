import { pilotAssessmentUrl } from "./pilotAssessmentUrl.js";
import { getLinkedReportPdf } from "./reportLinks.js";

// Share identical in-flight reads within the current authenticated session.
const reads = new Map();
function sharedRead(path) {
  const token = localStorage.getItem("attendx-auth-token");
  const key = JSON.stringify([token, path]);
  if (!reads.has(key)) {
    reads.set(key, request(path, { signal: AbortSignal.timeout(20000) }).finally(() => reads.delete(key)));
  }
  return reads.get(key);
}
async function request(path, options = {}) {
  const token = localStorage.getItem("attendx-auth-token");
  const headers = new Headers(options.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(pilotAssessmentUrl(path), { ...options, headers });
  const text = await response.text();
  let data = {};
  try { data = text ? JSON.parse(text) : {}; } catch {
    throw Object.assign(new Error("The workspace service returned an invalid response."), { status: response.status });
  }
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : data.detail?.message;
    throw Object.assign(new Error(detail || "The workspace request could not be completed."), { status: response.status });
  }
  return data;
}

export const listParticipants = () => request("/api/participants");
export const createParticipant = () => request("/api/participants", { method: "POST", body: "{}" });
export const listAssessmentSessions = () => sharedRead("/api/assessment-sessions");
export const createAssessmentSession = (participantId) => request("/api/assessment-sessions", { method: "POST", body: JSON.stringify({ participant_id: participantId }) });
export const recordConsent = (sessionId, consent) => request(`/api/assessment-sessions/${encodeURIComponent(sessionId)}/consent`, { method: "POST", body: JSON.stringify(consent) });
export const retryCognitiveEmail = (sessionId) => request(`/api/assessment-sessions/${encodeURIComponent(sessionId)}/cognitive-email/retry`, { method: "POST" });
const attemptQuery = (attemptId) => attemptId ? `?attempt=${encodeURIComponent(attemptId)}` : "";
export const getAssessmentSession = (sessionId, attemptId) => sharedRead(`/api/assessment-sessions/${encodeURIComponent(sessionId)}${attemptQuery(attemptId)}`);
export const getAnalysisReadiness = (sessionId) => request(`/api/assessment-sessions/${encodeURIComponent(sessionId)}/readiness`);
export const listClassificationReports = () => sharedRead("/api/reports");
export const requestSessionReport = (sessionId) => request(`/api/preview-sessions/${encodeURIComponent(sessionId)}`, { method: "POST" });
export const getAnalysisJob = (jobId) => sharedRead(`/api/analysis-jobs/${encodeURIComponent(jobId)}`);
export const getOnboarding = () => sharedRead("/api/onboarding");
const assessmentEmailPreference = "/api/auth/assessment-email-preference";
export const getAssessmentEmailPreference = signal => request(assessmentEmailPreference, {signal});
export const setAssessmentEmailPreference = (enabled, migrateLegacy = false, signal) => request(assessmentEmailPreference, {
  method:"PUT", signal, body:JSON.stringify(migrateLegacy ? {enabled, migrate_legacy:true} : {enabled}),
});
const reportCache = new Map();
const reportKey = id => JSON.stringify([localStorage.getItem("attendx-auth-token"),id]);
export function cachedAnalysisReport(id) {
  const hit=reportCache.get(reportKey(id));
  return hit && Date.now()-hit.time<300000 ? hit.value : null;
}
export async function getAnalysisReport(reportId) {
  const key=reportKey(reportId);
  let value;
  try{value=await sharedRead(`/api/reports/${encodeURIComponent(reportId)}`);}catch(error){reportCache.delete(key);throw error;}
  if(key===reportKey(reportId)) {
    reportCache.set(key,{time:Date.now(),value});
    while(reportCache.size>4)reportCache.delete(reportCache.keys().next().value);
  }
  return value;
}
export function clearReportCache(){reportCache.clear();collectionCache.clear();collectionReads.clear();collectionVersions.clear();visualCache.clear();visualReads.clear();visualGeneration++;}


export async function loadResearchWorkspace() {
  const [sessions, reports] = await Promise.all([listAssessmentSessions(), listClassificationReports()]);
  return { sessions, reports };
}

export function activeSessionStorageKey(userId) { return `attendx-active-assessment-session:${userId}`; }

export const getRecordingPreview = (sessionId, assetId, signal) => request(
  `/api/assessment-sessions/${encodeURIComponent(sessionId)}/recordings/${encodeURIComponent(assetId)}/preview`, { signal }
);


export const createWorkspaceAnalysis = (analysisType, cognitiveAcknowledged = false, cognitiveAge = null, autoReportEmail = true, minorPermission = null) => request("/api/workspace-analyses", {
  method: "POST", body: JSON.stringify({analysis_type: analysisType, cognitive_acknowledged: cognitiveAcknowledged, cognitive_age: cognitiveAge, guardian_acknowledged: minorPermission?.guardian === true, child_assent: minorPermission?.assent === true, authorized_use: minorPermission?.authorized === true, ...(analysisType === "cognitive" && cognitiveAcknowledged && autoReportEmail && minorPermission?.pdfEmailAuthorized === true ? {pdf_email_authorized:true} : {}), auto_report_email: analysisType === "cognitive" && cognitiveAcknowledged && autoReportEmail}),
});

export const getCognitivePdf = (id, attemptId) => getLinkedReportPdf("cognitive", id, undefined, attemptId);

export async function downloadCognitiveReport(id, pdf, attemptId) {
  const url = URL.createObjectURL(pdf || await getCognitivePdf(id, attemptId));
  const link = document.createElement("a");
  link.href = url;
  link.download = `AttenDx-${id}-cognitive.pdf`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const multimodalPath = id => `/api/multimodal/${encodeURIComponent(id)}`;
const collectionCache=new Map(), collectionReads=new Map(),collectionVersions=new Map();
export function cachedMultimodal(id){const hit=collectionCache.get(reportKey(id));return hit&&Date.now()-hit.time<300000?hit.value:null;}
function storeCollection(key,value,confirmed=true){collectionCache.set(key,{time:Date.now(),value,confirmed});while(collectionCache.size>4)collectionCache.delete(collectionCache.keys().next().value);return value;}
export function freshMultimodal(id){const hit=collectionCache.get(reportKey(id));return hit?.confirmed&&Date.now()-hit.time<10000?hit.value:null;}
export function rememberMultimodal(value,ownerToken=localStorage.getItem("attendx-auth-token"),confirmed=true){if(ownerToken===localStorage.getItem("attendx-auth-token")&&value?.session_id){const key=reportKey(value.session_id);collectionVersions.set(key,(collectionVersions.get(key)||0)+1);collectionReads.delete(key);storeCollection(key,value,confirmed);}return value;}
export function getMultimodal(id, signal) {
  const key=reportKey(id), version=collectionVersions.get(key)||0;
  if(!collectionReads.has(key)){
    const promise=request(multimodalPath(id),{signal:AbortSignal.timeout(12000)}).then(value=>{
      if(key!==reportKey(id))throw new DOMException("Account changed","AbortError");
      if((collectionVersions.get(key)||0)!==version)throw new DOMException("Collection changed","AbortError");
      return storeCollection(key,value);
    },error=>{if((collectionVersions.get(key)||0)===version&&[401,403,404].includes(error.status))collectionCache.delete(key);throw error;}).finally(()=>{if(collectionReads.get(key)===promise)collectionReads.delete(key);});
    collectionReads.set(key,promise);
  }
  const pending=collectionReads.get(key);
  if(!signal)return pending;
  // Cancelling the view must not cancel a shared prefetch. Never apply its result to an unmounted view.
  return new Promise((resolve,reject)=>{const abort=()=>reject(new DOMException("Navigation cancelled","AbortError"));if(signal.aborted)return abort();signal.addEventListener("abort",abort,{once:true});pending.then(resolve,reject).finally(()=>signal.removeEventListener("abort",abort));});
}
export function invalidateMultimodal(id){const key=reportKey(id);collectionVersions.set(key,(collectionVersions.get(key)||0)+1);collectionReads.delete(key);collectionCache.delete(key);}
export function prefetchMultimodal(id){if(id&&!cachedMultimodal(id))void getMultimodal(id).catch(()=>{});}
export function prefetchAnalysisReport(id){if(id&&!cachedAnalysisReport(id))void getAnalysisReport(id).catch(()=>{});}
export const saveMultimodalDetails = (id, body) => {
  const key=reportKey(id);
  return request(`${multimodalPath(id)}/details`, { method: "PUT", body: JSON.stringify(body) }).then(value=>{if(key===reportKey(id))rememberMultimodal(value);return value;});
};
export const saveReportDelivery = (id, mode) => request(`${multimodalPath(id)}/delivery`, { method: "PUT", body: JSON.stringify({ mode }) });
export const abandonMultimodal = id => {invalidateMultimodal(id);return request(`${multimodalPath(id)}/abandon`, { method: "POST" });};
export const retryMultimodalEmail = id => request(`${multimodalPath(id)}/retry-email`, { method: "POST" });
export const beginMultimodal = (id, {expectedSource, signal} = {}) => request(
  `/api/analysis-sessions/${encodeURIComponent(id)}${expectedSource ? `?expected_source=${encodeURIComponent(expectedSource)}` : ""}`,
  { method: "POST", signal },
);

export const saveFocusAttempt = (record, keepalive = false) => request("/api/behavioral-sessions", {
  method: "POST", body: JSON.stringify(record), keepalive,
});

const checkpointPath = "/api/focus-checkpoints";
export const listFocusCheckpoints = () => request(checkpointPath);
export const startFocusCheckpoint = (assessmentId,protocolVersion) => request(checkpointPath, {
  method:"POST", body:JSON.stringify({assessment_id:assessmentId,protocol_version:protocolVersion,claim_new:true}),
});
export const claimFocusCheckpoint = checkpoint => request(`${checkpointPath}/${checkpoint.attempt_id}/claim`, {
  method:"POST", body:JSON.stringify({revision:checkpoint.revision}),
});
export const updateFocusCheckpoint = (id, body, keepalive=false) => request(`${checkpointPath}/${id}`, {
  method:"PUT", body:JSON.stringify(body), keepalive,
});
export const discardFocusCheckpoint = (id, revision) => request(`${checkpointPath}/${id}?revision=${revision}`, {method:"DELETE"});

export async function verifyCognitivePdf(id, file, {signal, onPhase = () => {}} = {}) {
  const abortError = () => signal?.reason || new DOMException("Selection cancelled", "AbortError");
  if (signal?.aborted) throw abortError();
  onPhase("reading");
  if (file.size > 2 * 1024 * 1024) throw new Error("Choose a cognitive PDF no larger than 2 MB.");
  if (!file.name.toLowerCase().endsWith(".pdf") || await file.slice(0, 5).text() !== "%PDF-") {
    throw new Error("Choose a valid AttenDx PDF.");
  }
  const pdf = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    const abort = () => reader.abort();
    const release = () => signal?.removeEventListener("abort", abort);
    if (signal?.aborted) { reject(abortError()); return; }
    signal?.addEventListener("abort", abort, {once:true});
    reader.onload = () => { release(); resolve(reader.result.split(",", 2)[1]); };
    reader.onerror = () => { release(); reject(new Error("Could not read this PDF.")); };
    reader.onabort = () => { release(); reject(abortError()); };
    reader.readAsDataURL(file);
  });
  if (signal?.aborted) throw abortError();
  const token = localStorage.getItem("attendx-auth-token");
  if (!token) throw Object.assign(new Error("Sign in to use this cognitive PDF."), {status:401});
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const abort = () => xhr.abort();
    const release = () => signal?.removeEventListener("abort", abort);
    if (signal?.aborted) { reject(abortError()); return; }
    xhr.open("POST", pilotAssessmentUrl(multimodalPath(id) + "/cognitive-pdf-import"));
    xhr.timeout = 60_000;
    xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.setRequestHeader("Content-Type", "application/json");
    xhr.upload.onload = () => onPhase("verifying");
    xhr.onload = () => {
      release();
      if (signal?.aborted || token !== localStorage.getItem("attendx-auth-token")) { reject(abortError()); return; }
      let data;
      try { data = JSON.parse(xhr.responseText); }
      catch { reject(Object.assign(new Error("The verification service returned an invalid response."), {status:xhr.status})); return; }
      if (xhr.status < 200 || xhr.status >= 300) {
        const detail = typeof data?.detail === "string" ? data.detail : data?.detail?.message;
        reject(Object.assign(new Error(detail || "Could not verify this PDF."), {status:xhr.status}));
        return;
      }
      resolve(data);
    };
    xhr.onerror = () => { release(); reject(new Error("Could not reach the verification service. Check your connection and try again.")); };
    xhr.ontimeout = () => { release(); reject(new DOMException("Verification timed out", "TimeoutError")); };
    xhr.onabort = () => { release(); reject(abortError()); };
    signal?.addEventListener("abort", abort, {once:true});
    onPhase("uploading");
    try { xhr.send(JSON.stringify({pdf_base64:pdf})); }
    catch (error) { release(); reject(error); }
  });
}

export const selectCognitiveHistory = (id, source, {signal} = {}) =>
  request(multimodalPath(id)+"/cognitive-history/"+encodeURIComponent(source), { method:"POST", signal:signal || AbortSignal.timeout(60_000) });

export async function downloadVerifiedCognitivePdf(id, source, {signal, shouldDownload = () => true} = {}) {
  const url = multimodalPath(id)+"/cognitive-history/"+encodeURIComponent(source)+"/pdf";
  const token = localStorage.getItem("attendx-auth-token");
  if (!token) throw Object.assign(new Error("Sign in to download this PDF."), {status:401});
  const response = await fetch(pilotAssessmentUrl(url), {
    signal:signal || AbortSignal.timeout(30_000), redirect:"error", headers:{Authorization:`Bearer ${token}`},
  });
  if (!response.ok) throw Object.assign(new Error("The verified cognitive PDF is unavailable."), {status:response.status});
  if (!/^application\/pdf(?:\s*;|$)/i.test(response.headers.get("content-type") || "")) throw new Error("The service did not return a cognitive PDF.");
  const file = await response.blob();
  if (!shouldDownload() || signal?.aborted || token !== localStorage.getItem("attendx-auth-token")) return;
  return downloadCognitiveReport(id, file);
}

// Share immutable visual summaries between the report and its local explanation.
// Only memory, account-partitioned, bounded; never cache failed requests or MRI slices.
const visualCache=new Map(), visualReads=new Map();
let visualGeneration=0;
export function getReportVisual(report,params,signal){
  const path=`/api/reports/${encodeURIComponent(report)}/visuals?${new URLSearchParams(params)}`;
  if(!["eeg","mri-summary"].includes(params.kind))return request(path,{signal});
  if(signal?.aborted)return Promise.reject(new DOMException("Navigation cancelled","AbortError"));
  const key=reportKey(path),generation=visualGeneration;
  const valid=()=>key===reportKey(path)&&generation===visualGeneration;
  const hit=visualCache.get(key);
  if(hit && Date.now()-hit.time<120000)return Promise.resolve(hit.value).then(value=>{if(!valid()||signal?.aborted)throw new DOMException("View changed","AbortError");return value;});
  if(!visualReads.has(key)){
    const pending=request(path,{signal:AbortSignal.timeout(45000)}).then(value=>{
      if(!valid())throw new DOMException("Account changed","AbortError");
      visualCache.set(key,{time:Date.now(),value});
      while(visualCache.size>8)visualCache.delete(visualCache.keys().next().value);
      return value;
    }).finally(()=>{if(visualReads.get(key)===pending)visualReads.delete(key);});
    visualReads.set(key,pending);
  }
  const pending=visualReads.get(key);
  if(!signal)return pending.then(value=>{if(!valid())throw new DOMException("Account changed","AbortError");return value;});
  return new Promise((resolve,reject)=>{
    const abort=()=>reject(new DOMException("Navigation cancelled","AbortError"));
    signal.addEventListener("abort",abort,{once:true});
    pending.then(value=>{if(!valid()||signal.aborted)abort();else resolve(value);},reject).finally(()=>signal.removeEventListener("abort",abort));
  });
}
