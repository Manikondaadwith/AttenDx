import test from "node:test";
import assert from "node:assert/strict";
import { deriveCardSortFeatures, deriveFlankerFeatures, makeCardSortTrials, makeFlankerTrials } from "./behavioralAssessment.js";

test("Flanker sequence is reproducible and balanced across conditions and directions", () => {
  const first = makeFlankerTrials(1234);
  assert.deepEqual(first, makeFlankerTrials(1234));
  assert.equal(first.length, 20);
  assert.equal(first.filter((trial) => trial.trial_type === "congruent").length, 10);
  assert.equal(first.filter((trial) => trial.trial_type === "incongruent").length, 10);
  assert.equal(first.filter((trial) => trial.target_direction === "left").length, 10);
  assert.equal(first.filter((trial) => trial.target_direction === "right").length, 10);
  for (const condition of ["congruent", "incongruent"]) {
    assert.equal(first.filter((trial) => trial.condition === condition && trial.target_direction === "left").length, 5);
    assert.equal(first.filter((trial) => trial.condition === condition && trial.target_direction === "right").length, 5);
  }
  assert.ok(first.every((trial) => trial.is_practice !== true));
  for (let i = 3; i < first.length; i += 1) assert.ok(new Set(first.slice(i - 3, i + 1).map((trial) => trial.trial_type)).size > 1);
});

test("Card Sort sequence has balanced switch and repeat transitions and reproducible trials", () => {
  const trials = makeCardSortTrials(87);
  assert.deepEqual(trials, makeCardSortTrials(87));
  assert.equal(trials.length, 16);
  assert.equal(trials[0].trial_type, "initial");
  assert.equal(trials.filter((trial) => trial.current_rule === "color").length, 8);
  assert.equal(trials.filter((trial) => trial.current_rule === "shape").length, 8);
  const switches = trials.filter((trial) => trial.trial_type === "switch").length;
  const repeats = trials.filter((trial) => trial.trial_type === "repeat").length;
  assert.ok(Math.abs(switches - repeats) <= 1);
  assert.ok(trials.every((trial) => trial.correct_target === (trial.current_rule === "color" ? trial.color_side : trial.shape_side)));
  for (const combo of ["left-right", "right-left"]) {
    const [colorSide, shapeSide] = combo.split("-");
    assert.equal(trials.filter((trial) => trial.color_side === colorSide && trial.shape_side === shapeSide).length, 8);
  }
});

test("Flanker features summarize scored trials and preserve missing values", () => {
  const events = [
    { is_scored: true, condition: "congruent", is_correct: true, reaction_time_ms: 500 },
    { is_scored: true, condition: "incongruent", is_correct: true, reaction_time_ms: 650 },
    { is_scored: true, condition: "incongruent", is_correct: false, is_omission: false, response: "left", reaction_time_ms: 900 },
    { is_scored: true, event_type: "browser_tab_hidden", is_correct: null },
  ];
  const features = deriveFlankerFeatures(events);
  assert.equal(features.attendx_flanker_accuracy_overall, 2 / 3);
  assert.equal(features.attendx_flanker_congruency_rt_cost_ms, 150);
  assert.equal(features.attendx_flanker_valid_trial_count, 2);
  assert.equal(features.attendx_flanker_correct_response_count, 2);
  assert.equal(features.attendx_flanker_incorrect_response_count, 1);
  const empty = deriveFlankerFeatures([]);
  assert.equal(empty.attendx_flanker_median_rt_correct_ms, null);
  assert.ok(empty.attendx_flanker_quality_flags.includes("insufficient_valid_reaction_times"));
});

test("Card Sort identifies perseverative switch errors only", () => {
  const events = [
    { is_scored: true, trial_type: "repeat", current_rule: "color", previous_rule: "color", color_side: "left", shape_side: "right", response: "left", is_correct: true, reaction_time_ms: 700 },
    { is_scored: true, trial_type: "switch", current_rule: "shape", previous_rule: "color", color_side: "left", shape_side: "right", response: "left", is_correct: false, reaction_time_ms: 800 },
    { is_scored: true, trial_type: "switch", current_rule: "shape", previous_rule: "color", color_side: "right", shape_side: "left", response: "left", is_correct: true, reaction_time_ms: 900 },
  ];
  const features = deriveCardSortFeatures(events);
  assert.equal(features.attendx_dccs_perseverative_error_count, 1);
  assert.equal(features.attendx_dccs_switch_cost_ms, 200);
});
