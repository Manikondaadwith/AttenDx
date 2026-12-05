export const cognitivePhases = {
  selected: "File selected",
  reading: "Reading and validating your PDF",
  uploading: "Uploading your PDF",
  verifying: "Verifying authenticity and checking compatibility",
  selecting: "Checking compatibility and linking the selected assessment",
  accepted: "Cognitive measurements accepted",
  rejected: "Cognitive measurements not accepted",
};

export function cognitiveAccepted(collection, sessionId, expectedSource = null) {
  const source = collection?.selected_cognitive_source_id;
  return collection?.session_id === sessionId && collection.cognition_compatible &&
    typeof source === "string" && source && (!expectedSource || source === expectedSource)
    ? source : null;
}

export function uniqueHistorySources(history = []) {
  const sources = new Map();
  for (const row of history) {
    if (!row?.source_id) continue;
    const first = sources.get(row.source_id);
    sources.set(row.source_id, first ? {
      ...first,
      origin_report_ids:[...new Set([...(first.origin_report_ids || []), ...(row.origin_report_ids || [])])],
    } : row);
  }
  return [...sources.values()];
}

export function sourceDate(value) {
  if (!value) return "Date unavailable";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "Date unavailable";
  return date.toLocaleDateString(undefined, {dateStyle: "medium", ...(/^\d{4}-\d{2}-\d{2}$/.test(value) ? {timeZone:"UTC"} : {})});
}

export function pdfSize(bytes) {
  return bytes >= 1024 ** 2 ? `${(bytes / 1024 ** 2).toFixed(1)} MB`
    : bytes >= 1024 ? `${Math.round(bytes / 1024)} KB` : `${bytes} B`;
}

export function intakeError(reason) {
  if (reason?.status === 401) return "Your sign-in expired. Sign in again before using this assessment.";
  if (reason?.name === "TimeoutError" || reason?.status === 504) return "The service took too long to respond. Check this assessment or try again.";
  return reason?.message || "Could not check the cognitive measurements. Try again.";
}
