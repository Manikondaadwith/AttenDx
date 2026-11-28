import { buildScoutAssessmentContext } from "./services/scoutAssessmentContext.js";

// Use the Vite /api proxy by default. This keeps API and upload requests on
// the page's origin and avoids bypassing the configured backend port.
const API_BASE = import.meta.env.VITE_API_URL || "";

export async function checkBackend() {
  const response = await fetch(`${API_BASE}/api/health`);

  if (!response.ok) {
    throw new Error("Backend connection failed");
  }

  return response.json();
}

export async function fetchScoutStatus() {
  try {
    const response = await fetch(`${API_BASE}/api/scout/status`, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) return { configured: false };
    return await response.json();
  } catch {
    return { configured: false, unreachable: true };
  }
}

// XMLHttpRequest is used for upload progress and cancellation. The backend
// returns upload and structural-check metadata. Scientific QC is separate.
export function uploadResearchFileWithProgress(modality, file, sessionId, onProgress, { previewOnly = false, companions = [] } = {}) {
  const xhr = new XMLHttpRequest();
  const formData = new FormData();
  formData.append("file", file);
  for (const companion of companions) formData.append("companions",companion);
  const token = localStorage.getItem("attendx-auth-token");
  const promise = new Promise((resolve, reject) => {
    xhr.open("POST", `${API_BASE}/api/uploads/${modality}?session_id=${encodeURIComponent(sessionId)}`);
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    if (previewOnly) xhr.setRequestHeader("X-AttenDx-Preview-Only", "true");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () => {
      let data;
      try { data = JSON.parse(xhr.responseText); } catch { data = {}; }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else reject(new Error(data.detail || "Upload failed. Please try again."));
    };
    xhr.onerror = () => reject(new Error("Could not connect to the upload service."));
    xhr.onabort = () => reject(new DOMException("Upload cancelled", "AbortError"));
    xhr.send(formData);
  });
  return { promise, abort: () => xhr.abort() };
}

async function scoutRequest(path, body) {
  const controller = new AbortController();
  const timeout = globalThis.setTimeout(() => controller.abort(), 55000);
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
  } catch (error) {
    if (error.name === "AbortError") throw new Error("SCOUT took too long to respond. Please retry.");
    throw new Error("SCOUT could not connect to the assessment service. Check that the backend is running, then retry.");
  } finally {
    globalThis.clearTimeout(timeout);
  }
  let data = {};
  try { data = await response.json(); } catch { /* Report a stable user-facing error below. */ }
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((item) => item?.msg || "Invalid request").join(" ")
      : data.detail;
    throw new Error(detail || "SCOUT is unavailable. Please try again later.");
  }
  return data;
}

export async function requestScoutChat({ messages, report, siteContext, onChunk, signal: externalSignal }) {
  const controller = new AbortController();
  const abortFromCaller = () => controller.abort();
  externalSignal?.addEventListener("abort", abortFromCaller, { once: true });
  const timeout = globalThis.setTimeout(() => controller.abort(), 55000);
  let response;
  try {
    response = await fetch(`${API_BASE}/api/scout/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({
        messages: messages.slice(-16),
        report_context: buildScoutAssessmentContext(report),
        site_context: siteContext || null,
      }),
      signal: controller.signal,
    });
    if (!response.ok) {
      let data = {};
      try { data = await response.json(); } catch { /* Use the stable error below. */ }
      const detail = Array.isArray(data.detail) ? data.detail.map((item) => item?.msg || "Invalid request").join(" ") : data.detail;
      throw new Error(detail || "SCOUT is unavailable. Please retry.");
    }
    if (!response.body) throw new Error("SCOUT streaming is unavailable in this browser. Please reload and retry.");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let completeText = "";
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() || "";
      for (const frame of frames) {
        const lines = frame.split("\n");
        const eventType = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
        const data = lines.filter((line) => line.startsWith("data:")).map((line) => line.slice(5).trim()).join("\n");
        if (!data || data === "[DONE]") continue;
        let chunk;
        try { chunk = JSON.parse(data); } catch { continue; }
        if (eventType === "error") throw new Error(chunk.detail || "SCOUT could not complete the response. Retry the question.");
        if (typeof chunk.text === "string") {
          completeText += chunk.text;
          onChunk?.(completeText);
        }
      }
      if (done) break;
    }
    if (!completeText.trim()) throw new Error("SCOUT returned an empty response. Please retry.");
    return { response: completeText.trim() };
  } catch (error) {
    if (externalSignal?.aborted) throw error;
    if (error.name === "AbortError") throw new Error("SCOUT took too long to respond. Please retry.");
    if (error instanceof TypeError) throw new Error("SCOUT could not connect to the assessment service. Check that the backend is running, then retry.");
    throw error;
  } finally {
    globalThis.clearTimeout(timeout);
    externalSignal?.removeEventListener("abort", abortFromCaller);
  }
}

export function requestScoutSummary(report) {
  return scoutRequest("/api/scout/summary", { report_context: buildScoutAssessmentContext(report) });
}
