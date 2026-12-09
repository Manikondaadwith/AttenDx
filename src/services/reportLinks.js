import { pilotAssessmentUrl } from "./pilotAssessmentUrl.js";

const parameters = { multimodal: "analysis-report", cognitive: "cognitive-report" };
const validId = /^[A-Za-z0-9_-]{1,80}$/;
const tokenKey = "attendx-auth-token";

export function reportLinkTarget(search) {
  const params = new URLSearchParams(search);
  const types = Object.entries(parameters).filter(([, key]) => params.has(key));
  if (!types.length) return null;
  const [kind, key] = types[0];
  const [id] = params.getAll(key);
  const downloads = params.getAll("download");
  const attempts = params.getAll("attempt");
  if (types.length !== 1 || params.getAll(key).length !== 1 || !validId.test(id || "") ||
      downloads.length > 1 || (downloads.length === 1 && downloads[0] !== "pdf") ||
      (attempts.length > 0 && (kind !== "cognitive" || attempts.length !== 1 || !validId.test(attempts[0])))) {
    return { page: "Report link unavailable", id: null };
  }
  return {
    page: downloads.length ? "Report PDF" : kind === "multimodal" ? "Analysis" : "Cognitive report",
    id, kind, attemptId: attempts[0] || null,
  };
}

export function analysisJobLinkTarget(search) {
  const params = new URLSearchParams(search);
  if (!params.has("analysis-job")) return null;
  const ids = params.getAll("analysis-job");
  if (ids.length !== 1 || !validId.test(ids[0])) return {page:"Report link unavailable", id:null};
  return {page:"Analysis progress",id:ids[0]};
}

export function preserveAssessmentOnSignIn(search) {
  // This only recognizes internal IDs. It never treats a query parameter as a redirect URL.
  const report = reportLinkTarget(search);
  return report ? Boolean(report.id) : Boolean(analysisJobLinkTarget(search)?.id);
}

export function reportLinkKey(kind) {
  return Object.hasOwn(parameters, kind) ? parameters[kind] : null;
}

export function reportPdfPath(kind, id, attemptId) {
  if (!validId.test(id || "")) throw new Error("This report link is invalid.");
  if (kind === "associated-cognitive" && !attemptId) return `/api/reports/${encodeURIComponent(id)}/cognitive-pdf`;
  if (kind === "multimodal") return `/api/reports/${encodeURIComponent(id)}/pdf`;
  if (kind === "cognitive" && (!attemptId || validId.test(attemptId))) return `/api/assessment-sessions/${encodeURIComponent(id)}/cognitive-pdf${attemptId ? `?attempt=${encodeURIComponent(attemptId)}` : ""}`;
  throw new Error("This report link is invalid.");
}

export async function getLinkedReportPdf(kind, id, signal, attemptId) {
  const path = reportPdfPath(kind, id, attemptId);
  const token = localStorage.getItem(tokenKey);
  if (!token) throw Object.assign(new Error("Sign in to download the report."), { status: 401 });
  const response = await fetch(pilotAssessmentUrl(path), {
    method: "GET", headers: { Authorization: `Bearer ${token}` }, signal, redirect: "error",
  });
  if (signal?.aborted || localStorage.getItem(tokenKey) !== token) {
    throw new DOMException("The account changed.", "AbortError");
  }
  if (!response.ok) {
    const error = response.status === 401 ? "Sign in to download the report."
      : response.status === 404 || response.status === 403 ? "This report is not available for this account."
      : "Could not download the PDF. Try again.";
    throw Object.assign(new Error(error), { status: response.status });
  }
  if (!/^application\/pdf(?:\s*;|$)/i.test(response.headers.get("content-type") || "")) {
    throw new Error("The report service did not return a PDF.");
  }
  const pdf = await response.blob();
  if (signal?.aborted || localStorage.getItem(tokenKey) !== token) {
    throw new DOMException("The account changed.", "AbortError");
  }
  return pdf;
}

export function reportPdfName(kind, id) {
  return `AttenDx-${id}${["cognitive", "associated-cognitive"].includes(kind) ? "-cognitive" : ""}.pdf`;
}
