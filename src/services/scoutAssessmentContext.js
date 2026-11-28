import { REPORT_SUMMARY_POLICY_VERSION } from "../config/reportSummary.js";

const PRIVATE_OR_RAW_FIELD = /(^|_)(raw|events?|samples?|waveform|pixels?|image|file|path|password|token|secret|key)(_|$)/i;
const MAX_CONTEXT_CHARS = 24000;

function compactValue(value, depth = 0) {
  if (value == null || typeof value === "boolean" || typeof value === "number") return value;
  if (typeof value === "string") return value.slice(0, 500);
  if (depth >= 5) return "[omitted: nested data limit]";
  if (Array.isArray(value)) return value.slice(0, 80).map((item) => compactValue(item, depth + 1));
  if (typeof value !== "object") return undefined;
  return Object.fromEntries(Object.entries(value).slice(0, 100)
    .filter(([key]) => !PRIVATE_OR_RAW_FIELD.test(key))
    .map(([key, item]) => [key, compactValue(item, depth + 1)])
    .filter(([, item]) => item !== undefined));
}

export function buildScoutAssessmentContext(report) {
  if (!report) return {};
  const context = {
    assessment: {
      assessment_id: report.assessment_id || report.id || null,
      participant_id: report.participant_id || null,
      assessment_date: report.created_at || null,
      processing_status: report.status || null,
      report_version: report.report_version ?? null,
      task_protocol_version: report.task_version || null,
      feature_schema_version: report.feature_schema_version || report.saat_features?.featureSchemaVersion || null,
      persistence: report.persistence || null,
    },
    modalities: {
      available: report.available_modalities || {},
      selected_for_inference: report.selected_modalities || [],
    },
    saat: report.saat_features ? {
      task_version: report.task_version || report.saat_features.taskVersion || null,
      protocol_status: report.protocol_status || report.saat_features.protocolStatus || null,
      feature_schema_version: report.saat_features.featureSchemaVersion || report.feature_schema_version || null,
      conditions: report.saat_features.conditions || null,
      unscored_event_counts: report.saat_features.unscoredEventCounts || null,
      exclusion_rule: report.saat_features.exclusionRule || null,
    } : null,
    behavioral: report.behavioral_features ? {
      task_version: report.task_version || null,
      feature_schema_version: report.feature_schema_version || null,
      age_band: report.age_band || null,
      measurements: report.behavioral_features,
      model_compatibility: "pending_validation",
      interpretation: "Custom AttenDx research-inspired task measurements; not official NIH Toolbox standardized scores.",
    } : null,
    eeg: report.eeg_summary || null,
    structural_mri: report.mri_summary || null,
    model: report.model || { status: "unavailable" },
    saved_summary: report.summary ? {
      status: report.summary.status || null,
      text: report.summary.text || null,
      generated_at: report.summary.generated_at || null,
      provider: report.summary.provider || null,
      model: report.summary.model || null,
      source_report_version: report.summary.source_report_version ?? null,
      policy_version: report.summary.policy_version ?? null,
      stale: report.summary.status === "stale" || (report.summary.source_report_version != null && report.report_version != null && report.summary.source_report_version !== report.report_version) || (report.summary.status === "complete" && report.summary.policy_version !== REPORT_SUMMARY_POLICY_VERSION),
    } : null,
    quality: report.data_quality || report.quality || null,
    report_generation: report.report_generation || null,
  };
  let safe = compactValue(context);
  while (JSON.stringify(safe).length > MAX_CONTEXT_CHARS) {
    if (safe.saved_summary?.text) safe.saved_summary.text = safe.saved_summary.text.slice(0, Math.floor(safe.saved_summary.text.length / 2));
    else if (safe.eeg) safe.eeg = { status: "available", note: "Structured EEG context omitted because the report exceeded SCOUT's context limit." };
    else if (safe.structural_mri) safe.structural_mri = { status: "available", note: "Structured MRI context omitted because the report exceeded SCOUT's context limit." };
    else break;
  }
  return safe;
}

export function getScoutSuggestions(report) {
  if (!report) return [
    "Give me an overview of AttenDx.",
    "How do I complete an assessment?",
    "What information appears in saved reports?",
  ];
  const questions = ["Give me an overview of this assessment.", "What data was used in this assessment?"];
  const saat = report.saat_features;
  if (saat?.conditions) {
    questions.push("Explain the SAAT performance.");
    if (saat.conditions.sustained_attention && saat.conditions.inhibitory_control) questions.push("Compare sustained attention and inhibitory control.");
    if (Object.values(saat.conditions).some((condition) => condition.reactionTimeCount > 0)) questions.push("Explain the reaction-time variability.");
  }
  if (report.behavioral_features) {
    questions.push("Explain the AttenDx behavioral measurements.");
    questions.push("Are these official NIH Toolbox scores?");
  }
  if (report.eeg_summary) questions.push("Explain the EEG features and quality information.");
  if (report.mri_summary) questions.push("Summarise the available MRI-derived measurements.");
  if (report.model?.status === "complete") questions.push("Explain the saved model output and its limitations.");
  if (report.data_quality || report.quality) questions.push("Were there any data-quality issues?");
  return questions.slice(0, 6);
}

