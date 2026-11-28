import test from "node:test";
import assert from "node:assert/strict";
import { buildScoutAssessmentContext, getScoutSuggestions } from "./scoutAssessmentContext.js";

const fixture = {
  assessment_id: "fixture-sa-01",
  participant_id: "study-001",
  created_at: "2026-10-12T10:00:00Z",
  status: "completed",
  report_version: 3,
  task_version: "protocol-fixture-v1",
  available_modalities: { eeg: false, structural_mri: false, saat: true },
  selected_modalities: [],
  saat_features: {
    featureSchemaVersion: "fixture-schema-v1",
    conditions: {
      sustained_attention: { hits: 8, omissions: 2, targets: 10, hitRate: 0.8, falseAlarms: 1, nonTargets: 6, falseAlarmRate: 1 / 6, reactionTimeCount: 8, meanReactionTimeMs: 410 },
      inhibitory_control: { hits: 6, omissions: 4, targets: 10, hitRate: 0.6, falseAlarms: 2, nonTargets: 8, falseAlarmRate: 0.25, reactionTimeCount: 6, meanReactionTimeMs: 520 },
    },
    descriptiveTotalsAcrossConditions: { hits: 14, targets: 20 },
    unscoredEventCounts: { interruptions: 1 },
    raw_events: [{ stimulus_id: "must-not-be-forwarded" }],
  },
  eeg_summary: null,
  mri_summary: null,
  model: { status: "unavailable" },
};

test("SCOUT receives condition-specific rates and leaves missing modalities unavailable", () => {
  const context = buildScoutAssessmentContext(fixture);
  assert.equal(context.saat.conditions.sustained_attention.hits, 8);
  assert.equal(context.saat.conditions.sustained_attention.targets, 10);
  assert.equal(context.saat.conditions.sustained_attention.hitRate, 0.8);
  assert.equal(context.saat.conditions.inhibitory_control.falseAlarmRate, 0.25);
  assert.equal(context.eeg, null);
  assert.equal(context.structural_mri, null);
  assert.equal(context.model.status, "unavailable");
  assert.equal("pooled_descriptive_totals" in context.saat, false);
});

test("SCOUT context omits raw event streams and suggestions match recorded evidence", () => {
  const context = buildScoutAssessmentContext(fixture);
  assert.equal(JSON.stringify(context).includes("must-not-be-forwarded"), false);
  const suggestions = getScoutSuggestions(fixture);
  assert.ok(suggestions.includes("Compare sustained attention and inhibitory control."));
  assert.equal(suggestions.some((question) => question.toLowerCase().includes("eeg")), false);
  assert.equal(suggestions.some((question) => question.toLowerCase().includes("mri")), false);
  assert.equal(getScoutSuggestions({ assessment_id: "missing", saat_features: null }).includes("Explain the SAAT performance."), false);
});

