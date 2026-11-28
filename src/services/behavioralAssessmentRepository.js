import { pilotAssessmentUrl } from "./pilotAssessmentUrl.js";
import { BEHAVIORAL_FEATURE_SCHEMA_VERSION, BEHAVIORAL_TASK_VERSION } from "../features/behavioralAssessment.js";

function key(participantId) { return `attendx-behavioral-sessions:${participantId}`; }
function readLocal(participantId) {
  try {
    const parsed = JSON.parse(localStorage.getItem(key(participantId)) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch { return []; }
}
function writeLocal(participantId, sessions) {
  localStorage.setItem(key(participantId), JSON.stringify(sessions));
}

export function listBehavioralSessions(participantId, assessmentSessionId = null) {
  const sessions = readLocal(participantId);
  return assessmentSessionId ? sessions.filter((item) => item.assessment_session_id === assessmentSessionId) : sessions;
}

export async function hydrateBehavioralSessions(participantId, assessmentSessionId = null) {
  const token = localStorage.getItem("attendx-auth-token");
  if (!token) return readLocal(participantId);
  const query = assessmentSessionId ? `?assessment_session_id=${encodeURIComponent(assessmentSessionId)}` : "";
  const response = await fetch(pilotAssessmentUrl(`/api/behavioral-sessions${query}`), { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error("Could not load saved behavioral sessions.");
  const remote = await response.json();
  const local = readLocal(participantId);
  const byId = new Map(local.map((record) => [record.session_id, record]));
  for (const item of remote) byId.set(item.session_id, {
    session_id: item.session_id, assessment_session_id: item.assessment_session_id || assessmentSessionId, participant_id: participantId, task_version: item.task_version, feature_schema_version: item.data?.feature_schema_version, status: item.status,
    started_at: item.started_at, completed_at: item.completed_at,
    events: item.data?.events || [], features: item.data?.features || {}, task_summaries: item.data?.task_summaries || {}, metadata: item.data?.metadata || {}, persistence: "account_database",
  });
  const records = [...byId.values()].sort((a, b) => Date.parse(b.completed_at || b.started_at) - Date.parse(a.completed_at || a.started_at));
  writeLocal(participantId, records);
  return records;
}

export async function saveBehavioralSession(participantId, record, { keepalive = false } = {}) {
  const existing = readLocal(participantId);
  const next = [record, ...existing.filter((item) => item.session_id !== record.session_id)];
  writeLocal(participantId, next);
  const token = localStorage.getItem("attendx-auth-token");
  if (!token) return { ...record, persistence: "browser" };
  try {
    const response = await fetch(pilotAssessmentUrl("/api/behavioral-sessions"), {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        session_id: record.session_id,
        assessment_session_id: record.assessment_session_id,
        participant_id: participantId,
        task_version: BEHAVIORAL_TASK_VERSION,
        age_band: "unspecified",
        status: record.status,
        started_at: record.started_at,
        completed_at: record.completed_at || null,
        data: { feature_schema_version: BEHAVIORAL_FEATURE_SCHEMA_VERSION, events: record.events, features: record.features, task_summaries: record.task_summaries || {}, metadata: record.metadata },
      }),
      keepalive,
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Could not save the assessment to the account database.");
    const saved = { ...record, persistence: "account_database" };
    writeLocal(participantId, [saved, ...existing.filter((item) => item.session_id !== record.session_id)]);
    return saved;
  } catch (error) {
    return { ...record, persistence: "browser", persistence_error: error.message };
  }
}

export function behavioralReports(participantId) {
  return readLocal(participantId).map((session) => ({
    id: session.session_id,
    assessment_id: session.session_id,
    participant_id: participantId,
    title: "AttenDx Behavioral Assessment",
    created_at: session.completed_at || session.started_at,
    status: session.status,
    task_version: session.task_version || "unknown",
    feature_schema_version: session.feature_schema_version || "unknown",
    behavioral_features: session.status === "completed" ? session.features : null,
    task_summaries: session.task_summaries || {},
    behavioral_session: true,
    behavioral_events: session.events || [],
    behavioral_metadata: session.metadata || {},
    selected_modalities: [],
    model: { status: "unavailable", reason: "Custom AttenDx task measurements are not validated as NIH Toolbox scores or integrated into model inputs." },
    persistence: session.persistence || "browser",
  }));
}

export function getBehavioralReport(sessionId, participantId) {
  const session = readLocal(participantId).find((item) => item.session_id === sessionId && item.status === "completed");
  if (!session) return null;
  return behavioralReports(participantId).find((report) => report.assessment_id === sessionId) || null;
}
