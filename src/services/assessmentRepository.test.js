import test from "node:test";
import assert from "node:assert/strict";
import { updateAssessmentReport } from "./assessmentRepository.js";

class MemoryStorage {
  values = new Map();
  getItem(key) { return this.values.get(key) ?? null; }
  setItem(key, value) { this.values.set(key, String(value)); }
}

test("changing assessment source data marks the saved AI summary stale and preserves its source", () => {
  const priorStorage = globalThis.localStorage;
  const storage = new MemoryStorage();
  storage.setItem("attendx-assessment-reports-v1", JSON.stringify([{
    id: "report-fixture", assessment_id: "report-fixture", report_version: 4, status: "completed",
    summary: { status: "complete", text: "Prior explanatory summary", source_report_version: 4 },
  }]));
  globalThis.localStorage = storage;
  try {
    const updated = updateAssessmentReport("report-fixture", { saat_features: { conditions: {} } });
    assert.equal(updated.report_version, 5);
    assert.equal(updated.summary.status, "stale");
    assert.equal(updated.summary.text, "Prior explanatory summary");
    assert.equal(updated.summary.source_report_version, 4);
  } finally {
    if (priorStorage === undefined) delete globalThis.localStorage;
    else globalThis.localStorage = priorStorage;
  }
});

