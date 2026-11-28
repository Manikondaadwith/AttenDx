import test from "node:test";
import assert from "node:assert/strict";
import { eegExplanation, keyFinding, mapColor, powerLimit, scalpField } from "./eegPresentation.js";

test("Relative power uses a single upper limit across bands and recording conditions", () => {
  const conditions = { EC: { E1: { relative: { alpha: .37 } } }, EO: { E1: { relative: { delta: .62 } } } };
  assert.ok(Math.abs(powerLimit(conditions) - .7) < 1e-12);
  assert.deepEqual(mapColor(0), [37, 36, 120]);
  assert.deepEqual(mapColor(1), [161, 36, 34]);
});

test("The map is bounded by supported electrode locations and ignores excluded electrodes", () => {
  const sensors = [
    { id: "E1", x: .35, y: .35, status: "accepted" },
    { id: "E2", x: .65, y: .35, status: "accepted" },
    { id: "E3", x: .5, y: .63, status: "accepted" },
    { id: "bad", x: .5, y: .5, status: "excluded" },
  ];
  const values = Object.fromEntries([["E1", .1], ["E2", .3], ["E3", .2], ["bad", .99]]
    .map(([id, alpha]) => [id, { relative: { alpha } }]));
  const map = scalpField(sensors, values, "alpha", 25);
  assert.ok(Number.isNaN(map[0]));
  assert.ok(Number.isNaN(map[12 * 25 + 1]));
  assert.ok(map[12 * 25 + 12] > .1);
  assert.ok(Math.max(...map.filter(Number.isFinite)) < .301);
  assert.equal(scalpField(sensors, values, "theta"), null);
});

test("Ranked EEG effects describe positive, negative, opposing, and missing directions", () => {
  const input = {
    method: "frozen_feature_omission", condition: "EC", patterns: [
      { label: "Temporal delta activity", delta: .017 },
      { label: "Frontal theta activity", delta: -.06 },
      { label: "Posterior alpha power", delta: .025 },
      { label: "Alpha peak frequency", delta: -.01 },
      { label: "Frontal alpha activity", delta: .002 },
    ],
  };
  const { patterns } = eegExplanation(input);
  assert.equal(patterns.length, 4);
  assert.equal(patterns[0].label, "Frontal theta activity");
  assert.match(keyFinding(patterns), /away from the ADHD pattern.*opposite direction/);
  assert.match(keyFinding([{ label: "Alpha peak frequency", delta: .11 }]), /toward the ADHD pattern/);
  assert.equal(keyFinding(eegExplanation({ ...input, condition: "EO" }).patterns), null);
  assert.equal(keyFinding([]), null);
});
