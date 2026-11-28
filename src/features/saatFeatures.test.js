import test from "node:test";
import assert from "node:assert/strict";
import { extractSaatFeatures, SAAT_FEATURE_SCHEMA_VERSION } from "./saatFeatures.js";

const trial = (condition, stimulus_index, stimulus_position, outcome, reaction_time_ms = null, trial_valid = true) => ({
  participant_id: "fixture",
  assessment_id: "fixture-assessment",
  stimulus_id: `fixture-${stimulus_index}`,
  stimulus_index,
  condition,
  stimulus_position,
  stimulus_onset_epoch_ms: 1_000 + stimulus_index * 1_000,
  response_type: reaction_time_ms == null ? null : "space",
  reaction_time_ms,
  outcome,
  trial_valid,
});

test("extracts observed outcomes and reaction-time features separately per condition", () => {
  const events = [
    trial("sustained_attention", 1, "upper", "hit", 200),
    trial("sustained_attention", 2, "upper", "omission"),
    trial("sustained_attention", 3, "lower", "false_alarm", 150),
    trial("sustained_attention", 4, "lower", "correct_rejection"),
    trial("inhibitory_control", 5, "upper", "hit", 200),
    trial("inhibitory_control", 6, "upper", "hit", 400),
    trial("inhibitory_control", 7, "lower", "correct_rejection"),
    trial("inhibitory_control", 8, "lower", "correct_rejection"),
    trial("inhibitory_control", 9, "upper", "hit", 5, false),
    trial("inhibitory_control", 10, "upper", "interrupted", null, false),
    { event_type: "response_without_stimulus", outcome: "false_alarm", trial_valid: true },
  ];
  const profile = extractSaatFeatures(events);
  const sustained = profile.conditions.sustained_attention;
  const inhibitory = profile.conditions.inhibitory_control;

  assert.equal(profile.featureSchemaVersion, SAAT_FEATURE_SCHEMA_VERSION);
  assert.deepEqual([sustained.targets, sustained.hits, sustained.omissions, sustained.nonTargets, sustained.falseAlarms, sustained.correctRejections], [2, 1, 1, 2, 1, 1]);
  assert.equal(sustained.hitRate, 0.5);
  assert.equal(sustained.falseAlarmRate, 0.5);
  assert.equal(sustained.signalDetection.dPrime, 0);
  assert.equal(sustained.signalDetection.criterion, null);
  assert.equal(inhibitory.targets, 2, "invalid and interrupted events are excluded");
  assert.equal(inhibitory.hits, 2);
  assert.equal(inhibitory.nonTargets, 2);
  assert.equal(inhibitory.falseAlarms, 0);
  assert.equal(inhibitory.reactionTimeCount, 2, "reaction time uses correct target responses only");
  assert.equal(inhibitory.meanReactionTimeMs, 300);
  assert.equal(inhibitory.medianReactionTimeMs, 300);
  assert.ok(Math.abs(inhibitory.reactionTimeStandardDeviationMs - Math.sqrt(20_000)) < 1e-9);
  assert.ok(Math.abs(inhibitory.reactionTimeCoefficientOfVariation - Math.sqrt(20_000) / 300) < 1e-9);
  assert.ok(inhibitory.signalDetection.dPrime > 1.9);
  assert.equal(profile.unscoredEventCounts.invalidOrInterruptedTrials, 2);
  assert.equal(profile.unscoredEventCounts.standaloneResponses, 1);
});

test("keeps zero-denominator rates and unavailable signal detection values unavailable", () => {
  const empty = extractSaatFeatures([]);
  for (const metrics of Object.values(empty.conditions)) {
    assert.equal(metrics.hitRate, null);
    assert.equal(metrics.omissionRate, null);
    assert.equal(metrics.falseAlarmRate, null);
    assert.equal(metrics.correctRejectionRate, null);
    assert.equal(metrics.medianReactionTimeMs, null);
    assert.equal(metrics.signalDetection.dPrime, null);
  }
  assert.equal(empty.descriptiveTotalsAcrossConditions.hitRate, null);
  assert.equal(empty.descriptiveTotalsAcrossConditions.falseAlarmRate, null);
  assert.deepEqual(empty.descriptiveTotalsAcrossConditions.reactionTimeDistribution, []);
});
