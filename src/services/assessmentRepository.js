import { extractSaatFeatures } from "../features/saatFeatures.js";
import { saatProtocol } from "../config/saatProtocol.js";
import { behavioralReports } from "./behavioralAssessmentRepository.js";

const REPORTS_KEY = "attendx-assessment-reports-v1";
const LEGACY_SAAT_KEY = "attendx-saat-assessments";
const LEGACY_DEMO_REPORTS_KEY = "attendx-demo-reports";

function parseArray(key) {
  try {
    const value = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

function readStoredReports() {
  return parseArray(REPORTS_KEY);
}

function writeStoredReports(reports) {
  localStorage.setItem(REPORTS_KEY, JSON.stringify(reports));
}

function fromLegacySaat(assessment) {
  const events = assessment.events || [];
  const savedStimuli = new Set(events.filter((event) => event.stimulus_id && event.stimulus_onset_monotonic_ms != null).map((event) => event.stimulus_id));
  const incomplete = events.some((event) => event.event_type === "task_ended_early") || savedStimuli.size < saatProtocol.conditions.length * saatProtocol.scoredTrialsPerCondition;
  return {
    id: assessment.assessment_id,
    assessment_id: assessment.assessment_id,
    participant_id: events.find((event) => event.participant_id)?.participant_id || "local-participant",
    title: "SAAT Performance Profile",
    created_at: assessment.saved_at || events.find((event) => event.stimulus_onset_epoch_ms)?.stimulus_onset_epoch_ms
      ? assessment.saved_at || new Date(events.find((event) => event.stimulus_onset_epoch_ms).stimulus_onset_epoch_ms).toISOString()
      : null,
    status: incomplete ? "incomplete" : "completed",
    task_version: assessment.task_version || saatProtocol.version,
    protocol_status: assessment.protocol_status || saatProtocol.protocolStatus,
    feature_schema_version: null,
    saat_events: events,
    saat_features: extractSaatFeatures(events),
    selected_modalities: [],
    model: { status: "unavailable", reason: "No trained model integration is configured." },
    summary: { status: "not_generated", text: "", error: "Automatic AI summary has not been generated for this saved assessment." },
    persistence: "browser_local_prototype",
    report_version: assessment.report_version || 1,
  };
}

function materializeLegacyReports() {
  const stored = readStoredReports();
  const ids = new Set(stored.map((report) => report.assessment_id || report.id));
  let changed = false;
  for (const assessment of parseArray(LEGACY_SAAT_KEY)) {
    if (!assessment.assessment_id || ids.has(assessment.assessment_id)) continue;
    stored.push(fromLegacySaat(assessment));
    ids.add(assessment.assessment_id);
    changed = true;
  }
  if (changed) writeStoredReports(stored);
  return stored;
}

export function saveCompletedAssessment({ assessmentId, participantId = "local-participant", events }) {
  if (!assessmentId || !Array.isArray(events)) throw new Error("Assessment ID and event records are required.");
  const reports = materializeLegacyReports();
  const features = extractSaatFeatures(events);
  const existingIndex = reports.findIndex((report) => (report.assessment_id || report.id) === assessmentId);
  const prior = existingIndex >= 0 ? reports[existingIndex] : {};
  const report = {
    ...prior,
    id: assessmentId,
    assessment_id: assessmentId,
    participant_id: participantId,
    title: "SAAT Performance Profile",
    created_at: events.find((event) => event.stimulus_onset_epoch_ms)
      ? new Date(events.find((event) => event.stimulus_onset_epoch_ms).stimulus_onset_epoch_ms).toISOString()
      : new Date().toISOString(),
    status: "completed",
    task_version: saatProtocol.version,
    protocol_status: saatProtocol.protocolStatus,
    feature_schema_version: features.featureSchemaVersion,
    saat_events: events,
    saat_features: features,
    available_modalities: { eeg: false, structural_mri: false, saat: true },
    selected_modalities: [],
    model: { status: "unavailable", reason: "The backend currently exposes no trained model or supported feature schema." },
    summary: prior.summary?.status === "complete"
      ? { ...prior.summary, status: "stale", stale_since_version: (prior.report_version || 1) + 1 }
      : { status: "pending", text: "", error: null },
    persistence: "browser_local_prototype",
    report_version: existingIndex >= 0 ? (prior.report_version || 1) + 1 : 1,
  };
  if (existingIndex >= 0) reports[existingIndex] = { ...report, saat_events: events, saat_features: features, status: "completed" };
  else reports.unshift(report);
  writeStoredReports(reports);
  return reports[existingIndex >= 0 ? existingIndex : 0];
}

export function updateAssessmentReport(assessmentId, patch) {
  const reports = materializeLegacyReports();
  const index = reports.findIndex((report) => (report.assessment_id || report.id) === assessmentId);
  if (index < 0) throw new Error("The assessment report could not be found.");
  const current = reports[index];
  const sourceFields = ["status", "available_modalities", "selected_modalities", "task_version", "feature_schema_version", "saat_features", "eeg_summary", "mri_summary", "model", "data_quality", "quality"];
  const sourceChanged = sourceFields.some((key) => Object.hasOwn(patch, key));
  const nextVersion = (current.report_version || 1) + (sourceChanged ? 1 : 0);
  let summary = patch.summary || current.summary;
  if (sourceChanged && summary?.status === "complete") summary = { ...summary, status: "stale", stale_since_version: nextVersion };
  reports[index] = { ...current, ...patch, summary, report_version: nextVersion, updated_at: new Date().toISOString() };
  writeStoredReports(reports);
  return reports[index];
}

export function getAssessmentReport(assessmentId) {
  const reports = materializeLegacyReports();
  return reports.find((report) => (report.assessment_id || report.id) === assessmentId) || null;
}

export function listAssessmentReports(participantId = null) {
  const saved = materializeLegacyReports();
  const ids = new Set(saved.map((report) => report.assessment_id || report.id));
  const legacyDemos = parseArray(LEGACY_DEMO_REPORTS_KEY)
    .filter((report) => !ids.has(report.id))
    .map((report) => ({
      ...report,
      assessment_id: report.id,
      status: report.status || "simulated",
      model: { status: "simulated", result: report.model_result || null },
      persistence: "browser_local_prototype",
      legacy_demo: true,
    }));
  const behavioral = participantId ? behavioralReports(participantId) : [];
  const reports = [...behavioral, ...saved, ...legacyDemos].sort((a, b) => Date.parse(b.created_at || 0) - Date.parse(a.created_at || 0));
  return participantId ? reports.filter((report) => report.participant_id === participantId) : reports;
}

export const assessmentRepositoryStatus = "Local browser prototype storage. Records are not shared across users or devices and have no server-side access control.";
