import { saatProtocol } from "../config/saatProtocol.js";

export const SAAT_FEATURE_SCHEMA_VERSION = "attendx-saat-features-1.0.0";

// Acklam's inverse-normal approximation; inputs are clamped by the caller.
function inverseNormalCdf(p) {
  const a = [-39.6968302866538, 220.946098424521, -275.928510446969, 138.357751867269, -30.6647980661472, 2.50662827745924];
  const b = [-54.4760987982241, 161.585836858041, -155.698979859887, 66.8013118877197, -13.2806815528857];
  const c = [-0.00778489400243029, -0.322396458041136, -2.40075827716184, -2.54973253934373, 4.37466414146497, 2.93816398269878];
  const d = [0.00778469570904146, 0.32246712907004, 2.445134137143, 3.75440866190742];
  const low = 0.02425;
  const high = 1 - low;
  if (p < low) {
    const q = Math.sqrt(-2 * Math.log(p));
    return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  if (p > high) {
    const q = Math.sqrt(-2 * Math.log(1 - p));
    return -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  const q = p - 0.5;
  const r = q * q;
  return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q /
    (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
}

const ratio = (numerator, denominator) => denominator > 0 ? numerator / denominator : null;
const mean = (values) => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
const median = (values) => {
  if (!values.length) return null;
  const sorted = [...values].sort((left, right) => left - right);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};

function summarizeCondition(events, condition) {
  const trials = events.filter((event) =>
    event.condition === condition &&
    event.stimulus_id &&
    event.trial_valid !== false &&
    event.outcome !== "interrupted" &&
    ["upper", "lower"].includes(event.stimulus_position) &&
    ["hit", "omission", "false_alarm", "correct_rejection"].includes(event.outcome)
  );
  const targets = trials.filter((event) => event.stimulus_position === "upper");
  const nonTargets = trials.filter((event) => event.stimulus_position === "lower");
  const hits = targets.filter((event) => event.outcome === "hit").length;
  const omissions = targets.filter((event) => event.outcome === "omission").length;
  const falseAlarms = nonTargets.filter((event) => event.outcome === "false_alarm").length;
  const correctRejections = nonTargets.filter((event) => event.outcome === "correct_rejection").length;
  const reactionTimes = targets
    .filter((event) => event.outcome === "hit" && event.response_type && Number.isFinite(event.reaction_time_ms) && event.reaction_time_ms >= 0)
    .map((event) => event.reaction_time_ms);
  const average = mean(reactionTimes);
  const medianReactionTime = median(reactionTimes);
  const sampleSd = reactionTimes.length > 1
    ? Math.sqrt(reactionTimes.reduce((sum, value) => sum + (value - average) ** 2, 0) / (reactionTimes.length - 1))
    : null;
  const correctedHitRate = targets.length ? (hits + 0.5) / (targets.length + 1) : null;
  const correctedFalseAlarmRate = nonTargets.length ? (falseAlarms + 0.5) / (nonTargets.length + 1) : null;
  const dPrime = correctedHitRate === null || correctedFalseAlarmRate === null
    ? null
    : inverseNormalCdf(correctedHitRate) - inverseNormalCdf(correctedFalseAlarmRate);

  return {
    condition,
    validTrials: trials.length,
    targets: targets.length,
    hits,
    omissions,
    hitRate: ratio(hits, targets.length),
    omissionRate: ratio(omissions, targets.length),
    nonTargets: nonTargets.length,
    falseAlarms,
    correctRejections,
    falseAlarmRate: ratio(falseAlarms, nonTargets.length),
    correctRejectionRate: ratio(correctRejections, nonTargets.length),
    reactionTimeCount: reactionTimes.length,
    reactionTimesMs: reactionTimes,
    meanReactionTimeMs: average,
    medianReactionTimeMs: medianReactionTime,
    reactionTimeStandardDeviationMs: sampleSd,
    reactionTimeCoefficientOfVariation: average > 0 && sampleSd !== null ? sampleSd / average : null,
    signalDetection: {
      correctedHitRate,
      correctedFalseAlarmRate,
      dPrime,
      criterion: saatProtocol.supportsResponseCriterion === true && correctedHitRate !== null && correctedFalseAlarmRate !== null
        ? -0.5 * (inverseNormalCdf(correctedHitRate) + inverseNormalCdf(correctedFalseAlarmRate))
        : null,
      criterionUnavailableReason: saatProtocol.supportsResponseCriterion === true
        ? (targets.length && nonTargets.length ? null : "Valid target and non-target observations are required.")
        : "The current task protocol does not specify response-criterion interpretation.",
    },
    validEventIds: trials.map((event) => event.stimulus_id),
  };
}

export function extractSaatFeatures(events = []) {
  const conditions = Object.fromEntries(saatProtocol.conditions.map((condition) => [condition, summarizeCondition(events, condition)]));
  const allScored = Object.values(conditions);
  const sum = (key) => allScored.reduce((total, condition) => total + condition[key], 0);
  const targetCount = sum("targets");
  const nonTargetCount = sum("nonTargets");
  const hits = sum("hits");
  const omissions = sum("omissions");
  const falseAlarms = sum("falseAlarms");
  const correctRejections = sum("correctRejections");
  const reactionTimesMs = allScored.flatMap((condition) => condition.reactionTimesMs);
  const allAverage = mean(reactionTimesMs);
  const allMedian = median(reactionTimesMs);
  const allSd = reactionTimesMs.length > 1
    ? Math.sqrt(reactionTimesMs.reduce((total, value) => total + (value - allAverage) ** 2, 0) / (reactionTimesMs.length - 1))
    : null;
  const histogramBins = reactionTimesMs.length ? Math.max(1, Math.ceil(Math.sqrt(reactionTimesMs.length))) : 0;
  const minRt = reactionTimesMs.length ? Math.min(...reactionTimesMs) : null;
  const maxRt = reactionTimesMs.length ? Math.max(...reactionTimesMs) : null;
  const binWidth = histogramBins ? Math.max(1, (maxRt - minRt) / histogramBins || 1) : null;
  const reactionTimeDistribution = histogramBins
    ? Array.from({ length: histogramBins }, (_, index) => {
        const startMs = minRt + index * binWidth;
        const endMs = index === histogramBins - 1 ? maxRt : startMs + binWidth;
        const count = reactionTimesMs.filter((value) => value >= startMs && (index === histogramBins - 1 ? value <= endMs : value < endMs)).length;
        return { startMs, endMs, count };
      })
    : [];

  return {
    featureSchemaVersion: SAAT_FEATURE_SCHEMA_VERSION,
    taskVersion: saatProtocol.version,
    protocolStatus: saatProtocol.protocolStatus,
    exclusionRule: "Only valid, completed stimulus events with a recognized protocol outcome are scored; interrupted, invalid, and standalone response events are retained in raw events but excluded from denominators.",
    conditions,
    descriptiveTotalsAcrossConditions: {
      note: "Pooled descriptive counts/rates only; condition results remain separate and no composite score is calculated.",
      validTrials: sum("validTrials"),
      targets: targetCount,
      hits,
      omissions,
      hitRate: ratio(hits, targetCount),
      omissionRate: ratio(omissions, targetCount),
      nonTargets: nonTargetCount,
      falseAlarms,
      correctRejections,
      falseAlarmRate: ratio(falseAlarms, nonTargetCount),
      correctRejectionRate: ratio(correctRejections, nonTargetCount),
      reactionTimeCount: reactionTimesMs.length,
      meanReactionTimeMs: allAverage,
      medianReactionTimeMs: allMedian,
      reactionTimeStandardDeviationMs: allSd,
      reactionTimeCoefficientOfVariation: allAverage > 0 && allSd !== null ? allSd / allAverage : null,
      reactionTimesMs,
      reactionTimeDistribution,
      signalDetection: {
        dPrime: null,
        criterion: null,
        unavailableReason: "Signal-detection measures are reported per condition to avoid combining distinct task conditions.",
      },
    },
    unscoredEventCounts: {
      invalidOrInterruptedTrials: events.filter((event) => event.stimulus_id && (event.trial_valid === false || event.outcome === "interrupted")).length,
      standaloneResponses: events.filter((event) => ["response_without_stimulus", "response_after_window", "unexpected_additional_response"].includes(event.event_type)).length,
      interruptions: events.filter((event) => event.event_type === "interruption").length,
    },
  };
}
