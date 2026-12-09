const scientificStatus = {
  queued: "Analysis queued",
  processing: "Analysis processing",
  delayed: "Analysis delayed",
  interrupted: "Analysis interrupted",
  completed: "Analysis completed",
  failed: "Analysis failed",
  cancelled: "Analysis cancelled",
};

export function analysisStatusLabel(job) {
  if (!job) return "";
  const {status, processing_status: processing} = job;
  // Scientific terminal state wins over any stale display/notification state.
  if (["completed", "failed", "cancelled"].includes(status)) return scientificStatus[status];
  if (["queued", "running"].includes(status) && ["delayed", "interrupted"].includes(processing)) {
    return scientificStatus[processing];
  }
  return scientificStatus[status === "running" ? "processing" : status] || "";
}

export function reportDocumentLabel(job) {
  if (!job || job.status && job.status !== "completed") return "";
  if (job.document_status === "preparing") return "Preparing report documents";
  if (job.document_status === "unavailable") return "Report documents are temporarily unavailable";
  return "";
}

export function reportEmailLabel(job, kind = "multimodal") {
  const status = job?.email_status;
  if (status === "sent") {
    if (job.email_delivery === "pdf_attachment") {
      if (kind === "multimodal" && job.email_attachment_count === 2) return "Both assessment PDFs sent to your email";
      if (kind === "cognitive" && job.email_attachment_count === 1) return "Cognitive assessment PDF sent to your email";
      return "Report email sent"; // Legacy records may not identify which PDFs were attached.
    }
    if (job.email_delivery === "secure_link") return "Secure report link sent to your email";
    return "Report email sent";
  }
  return {
    pending:"Report email pending",
    sending:"Sending report email",
    failed:"Report email could not be sent",
    delivery_uncertain:"Email delivery could not be confirmed. Check your inbox.",
    disabled:"Report emails off for this assessment",
  }[status] || "";
}

export function reportDeliveryInProgress(job) {
  return Boolean(job && (job.document_status === "preparing" || ["pending", "sending"].includes(job.email_status)));
}

export function updateReportDelivery(item, job) {
  const fields = ["document_status", "email_status", "email_delivery", "email_attachment_count"];
  const updates = Object.fromEntries(fields.filter(key => Object.hasOwn(job, key) && job[key] !== undefined).map(key => [key, job[key]]));
  return Object.keys(updates).some(key => updates[key] !== item[key]) ? {...item, ...updates} : item;
}
