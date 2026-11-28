export function collectionStage(collection) {
  if (!collection?.details) return "details";
  if (!collection.assets.some(asset => asset.modality === "eeg")) return "eeg";
  if (!collection.assets.some(asset => asset.modality === "mri")) return "mri";
  return collection.cognition_compatible || collection.can_begin || collection.cognition_recorded ? "ready" : "cognition";
}

export function analysisVisual(job, ready) {
  if (!job || job.kind !== "multimodal") return ready ? "ready" : null;
  if (job.status === "completed" && job.report_id) return "complete";
  if (job.status === "failed" || job.status === "cancelled") return job.status;
  if (job.status === "queued") return "queued";
  if (job.status === "running") {
    return {
      preprocessing: "preparing", feature_extraction: "preparing", preprocessing_eeg: "preparing",
      preprocessing_mri: "preparing", processing_behavior: "preparing", feature_validation: "preparing", fusion: "fusion", report_generation: "report",
    }[job.phase] || "running";
  }
  return null;
}

export function reportHref(id) {
  return `?analysis-report=${encodeURIComponent(id)}`;
}

// ATTENDX_AUTO_ANALYSIS_V1
export function autoAnalysisDecision({requested, loading, stage, data, id, job, busy}) {
  if (!requested || loading || busy || stage || !data || data.session_id!==id) return "wait";
  if (job || data.job || !data.can_begin || collectionStage(data)!=="ready") return "stop";
  return "submit";
}
