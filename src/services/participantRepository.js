import { pilotAssessmentUrl } from "./pilotAssessmentUrl.js";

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
export const getAssessmentSession = (sessionId) => request(`/api/assessment-sessions/${encodeURIComponent(sessionId)}`);
export const getAnalysisReadiness = (sessionId) => request(`/api/assessment-sessions/${encodeURIComponent(sessionId)}/readiness`);
export const listClassificationReports = () => sharedRead("/api/reports");
export const requestSessionReport = (sessionId) => request(`/api/preview-sessions/${encodeURIComponent(sessionId)}`, { method: "POST" });
export const getAnalysisJob = (jobId) => sharedRead(`/api/analysis-jobs/${encodeURIComponent(jobId)}`);
export const getOnboarding = () => sharedRead("/api/onboarding");
export const getAnalysisReport = (reportId) => request(`/api/reports/${encodeURIComponent(reportId)}`);

export async function loadResearchWorkspace() {
  const [sessions, reports] = await Promise.all([listAssessmentSessions(), listClassificationReports()]);
  return { sessions, reports };
}

export function activeSessionStorageKey(userId) { return `attendx-active-assessment-session:${userId}`; }

export const getRecordingPreview = (sessionId, assetId, signal) => request(
  `/api/assessment-sessions/${encodeURIComponent(sessionId)}/recordings/${encodeURIComponent(assetId)}/preview`, { signal }
);


export const createWorkspaceAnalysis = (analysisType, cognitiveAcknowledged = false, cognitiveAge = null) => request("/api/workspace-analyses", {
  method: "POST", body: JSON.stringify({analysis_type: analysisType, cognitive_acknowledged: cognitiveAcknowledged, cognitive_age: cognitiveAge}),
});

export async function getCognitivePdf(id) {
  const response = await fetch(pilotAssessmentUrl(`/api/assessment-sessions/${encodeURIComponent(id)}/cognitive-pdf`), {
    headers: {Authorization: `Bearer ${localStorage.getItem("attendx-auth-token")}`},
  });
  if (!response.ok) throw new Error("Could not download the cognitive report.");
  return response.blob();
}

export async function downloadCognitiveReport(id, pdf) {
  const url = URL.createObjectURL(pdf || await getCognitivePdf(id));
  const link = document.createElement("a");
  link.href = url;
  link.download = `AttenDx-${id}-cognitive.pdf`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const multimodalPath = id => `/api/multimodal/${encodeURIComponent(id)}`;
export function getMultimodal(id, signal) {
  const timeout = AbortSignal.timeout(12000);
  return request(multimodalPath(id), { signal: signal ? AbortSignal.any([signal, timeout]) : timeout });
}
export const saveMultimodalDetails = (id, body) => request(`${multimodalPath(id)}/details`, { method: "PUT", body: JSON.stringify(body) });
export const saveReportDelivery = (id, mode) => request(`${multimodalPath(id)}/delivery`, { method: "PUT", body: JSON.stringify({ mode }) });
export const abandonMultimodal = id => request(`${multimodalPath(id)}/abandon`, { method: "POST" });
export const retryMultimodalEmail = id => request(`${multimodalPath(id)}/retry-email`, { method: "POST" });
export const beginMultimodal = id => request(`/api/analysis-sessions/${encodeURIComponent(id)}`, { method: "POST" });

export const saveFocusAttempt = (record, keepalive = false) => request("/api/behavioral-sessions", {
  method: "POST", body: JSON.stringify(record), keepalive,
});

const checkpointPath = "/api/focus-checkpoints";
export const listFocusCheckpoints = () => request(checkpointPath);
export const startFocusCheckpoint = (assessmentId,protocolVersion) => request(checkpointPath, {
  method:"POST", body:JSON.stringify({assessment_id:assessmentId,protocol_version:protocolVersion}),
});
export const claimFocusCheckpoint = checkpoint => request(`${checkpointPath}/${checkpoint.attempt_id}/claim`, {
  method:"POST", body:JSON.stringify({revision:checkpoint.revision}),
});
export const updateFocusCheckpoint = (id, body, keepalive=false) => request(`${checkpointPath}/${id}`, {
  method:"PUT", body:JSON.stringify(body), keepalive,
});
export const discardFocusCheckpoint = (id, revision) => request(`${checkpointPath}/${id}?revision=${revision}`, {method:"DELETE"});

export async function verifyCognitivePdf(id, file) {
  if (file.size > 2 * 1024 * 1024) throw new Error("Choose a cognitive PDF no larger than 2 MB.");
  const pdf = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",", 2)[1]);
    reader.onerror = () => reject(new Error("Could not read this PDF."));
    reader.readAsDataURL(file);
  });
  return request(multimodalPath(id)+"/cognitive-pdf-import", {
    method:"POST", body:JSON.stringify({pdf_base64:pdf}),
  });
}

export const selectCognitiveHistory = (id, source) =>
  request(multimodalPath(id)+"/cognitive-history/"+encodeURIComponent(source), { method:"POST" });

export async function downloadVerifiedCognitivePdf(id, source) {
  const url = multimodalPath(id)+"/cognitive-history/"+encodeURIComponent(source)+"/pdf";
  const response = await fetch(pilotAssessmentUrl(url),{headers:{Authorization:`Bearer ${localStorage.getItem("attendx-auth-token")}`}});
  if (!response.ok) throw new Error("The verified cognitive PDF is unavailable.");
  return downloadCognitiveReport(id, await response.blob());
}

export const getReportVisual = (report, params, signal) =>
  request(`/api/reports/${encodeURIComponent(report)}/visuals?${new URLSearchParams(params)}`, {signal});
