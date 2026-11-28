import test from "node:test";
import assert from "node:assert/strict";
import { getBehavioralReport, saveBehavioralSession } from "./behavioralAssessmentRepository.js";

function memoryStorage() {
  const values = new Map();
  return {
    getItem: (name) => values.get(name) ?? null,
    setItem: (name, value) => values.set(name, String(value)),
    removeItem: (name) => values.delete(name),
  };
}

test("only completed behavioral sessions open combined reports; incomplete sessions keep partial summaries", async () => {
  globalThis.localStorage = memoryStorage();
  const partial = {
    session_id: "partial-session", task_version: "attendx-flanker-cardsort-v2", feature_schema_version: "attendx-behavioral-features-v2", status: "incomplete", started_at: "2026-11-18T00:00:00.000Z",
    events: [{ task_name: "flanker", is_scored: true }], features: { attendx_flanker_accuracy_overall: 0.75 },
    task_summaries: { flanker: { attendx_flanker_accuracy_overall: 0.75 } }, metadata: { partial: true },
  };
  await saveBehavioralSession("participant-a", partial);
  assert.equal(getBehavioralReport("partial-session", "participant-a"), null);

  const complete = { ...partial, session_id: "complete-session", status: "completed", completed_at: "2026-11-18T00:05:00.000Z" };
  await saveBehavioralSession("participant-a", complete);
  const report = getBehavioralReport("complete-session", "participant-a");
  assert.equal(report.behavioral_session, true);
  assert.equal(report.task_version, "attendx-flanker-cardsort-v2");
  assert.equal(report.feature_schema_version, "attendx-behavioral-features-v2");
  assert.equal(report.behavioral_features.attendx_flanker_accuracy_overall, 0.75);
});
