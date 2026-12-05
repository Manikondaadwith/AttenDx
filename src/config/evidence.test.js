import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { candidates, cohorts, negativePredictiveValue, researchModelName, researchPaperTitle, recordingStatus, selectedResearchModel } from "./evidence.js";

test("candidate architecture and metrics stay bound to the exact frozen recipe", () => {
  assert.deepEqual(candidates.map(candidate => candidate.id), [
    "MEAN__EEG_A__MRI_C__BEH_E@@MAXMIN",
    "SHRINK__EEG_B__MRI_D__BEH_E@@BALANCED",
    "SHRINK__EEG_A__MRI_VBM__BEH_E+BEH_F@@BALANCED",
  ]);
  assert.deepEqual(candidates.map(candidate => (100 * candidate.historical.BA).toFixed(2)), ["71.15", "75.69", "80.04"]);
  for (const candidate of candidates) {
    assert(candidate.behavior.includes("BEH_E"));
    for (const [split, counts] of Object.entries(cohorts)) {
      const { TP, FN, FP, TN, BA } = candidate[split];
      assert.equal(TP + FN, counts.adhd);
      assert.equal(FP + TN, counts.nodx);
      assert.ok(Math.abs(BA - (TP / counts.adhd + TN / counts.nodx) / 2) < 1e-12);
    }
  }
});

test("the research brief uses the official paper title", () => {
  assert.equal(researchPaperTitle, "Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification");
});

test("the research brief uses the manuscript model name and exact approved PNG", () => {
  assert.equal(researchModelName, "Attention-free Multimodal Fusion Network (AMFN)");
  const approved = readFileSync(new URL("../../public/assets/amfn-model-architecture.png", import.meta.url));
  assert.equal(createHash("sha256").update(approved).digest("hex"), "807977aa0346854938b67ba2b7a54bd2097a208c50499e3eb413d2b89cd6fb4a");
  assert.equal(approved.readUInt32BE(16), 1500);
  assert.equal(approved.readUInt32BE(20), 813);
});

test("the public brief uses AMFN's frozen threshold and aggregate results", () => {
  const model = selectedResearchModel;
  assert.equal(model.id, "SHRINK__EEG_A__MRI_VBM__BEH_E+BEH_F@@BALANCED");
  assert.equal(model.threshold.standardized, -0.5979124618052899);
  assert.deepEqual(Object.keys(cohorts).map(split => (100 * negativePredictiveValue(model[split])).toFixed(2)), ["25.78", "37.50"]);
  assert.equal(model.threshold.calibrated, 0.8233600276082677);
  const metrics = ["AUC", "PR_AUC", "ACC", "BA", "SENS", "SPEC", "PRECISION", "F1", "F1_NODX", "MACRO_F1"];
  const observed = [
    ["74.45", "94.95", "65.81", "69.64", "64.29", "75.00", "93.96", "76.34", "38.37", "57.36"],
    ["79.31", "95.29", "78.75", "80.04", "78.26", "81.82", "96.43", "86.40", "51.43", "68.91"],
  ];
  for (const [index, split] of ["development", "historical"].entries()) {
    assert.deepEqual(metrics.map(metric => (model[split][metric] * 100).toFixed(2)), observed[index]);
  }
  assert.deepEqual([model.development.MCC.toFixed(4), model.historical.MCC.toFixed(4)], ["0.2785", "0.4515"]);
  assert.deepEqual(
    ["development", "historical"].map(split => ["TP", "FN", "TN", "FP"].map(key => model[split][key])),
    [[171, 95, 33, 11], [54, 15, 9, 2]],
  );
});

test("a file under review is distinct from structurally checked input", () => {
  assert.equal(recordingStatus(), "Awaiting file");
  assert.equal(recordingStatus({ validation_status: "review_required" }), "Received · review required");
  assert.equal(recordingStatus({ validation_status: "passed" }), "Structure checked");
});
