export const BEHAVIORAL_TASK_VERSION = "attendx-flanker-cardsort-v2";
export const BEHAVIORAL_FEATURE_SCHEMA_VERSION = "attendx-behavioral-features-v2";

export function seededRandom(seed) {
  let state = (Number(seed) >>> 0) || 1;
  return () => {
    state += 0x6D2B79F5;
    let t = state;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function shuffled(items, random) {
  const result = [...items];
  for (let i = result.length - 1; i > 0; i -= 1) {
    const j = Math.floor(random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

function shuffleLimited(items, random, key, maxRun = 3) {
  for (let attempt = 0; attempt < 500; attempt += 1) {
    const candidate = shuffled(items, random);
    let run = 1, ok = true;
    for (let i = 1; i < candidate.length; i += 1) {
      run = key(candidate[i]) === key(candidate[i - 1]) ? run + 1 : 1;
      if (run > maxRun) { ok = false; break; }
    }
    if (ok) return candidate;
  }
  return shuffled(items, random);
}

export function makeFlankerTrials(seed = Date.now(), repeatsPerCell = 5) {
  const random = seededRandom(seed);
  const cells = [];
  for (const condition of ["congruent", "incongruent"]) {
    for (const targetDirection of ["left", "right"]) {
      for (let repeat = 0; repeat < repeatsPerCell; repeat += 1) cells.push({ condition, target_direction: targetDirection });
    }
  }
  return shuffleLimited(cells, random, (trial) => trial.condition, 3)
    .map((trial, index) => ({
      ...trial,
      trial_index: index + 1,
      trial_type: trial.condition,
      flanker_direction: trial.condition === "congruent" ? trial.target_direction : trial.target_direction === "left" ? "right" : "left",
      stimulus_id: `flanker-${seed}-${index + 1}`,
    }));
}

export function makeCardSortTrials(seed = Date.now(), count = 16, balanceCorrect = false) {
  const random = seededRandom(seed);
  let rules = null;
  for (let attempt = 0; attempt < 500; attempt += 1) {
    const candidate = shuffleLimited([...Array(Math.ceil(count / 2)).fill("color"), ...Array(Math.floor(count / 2)).fill("shape")], random, (rule) => rule, 3);
    const switches = candidate.slice(1).filter((rule, index) => rule !== candidate[index]).length;
    if (Math.abs(switches - (count - 1 - switches)) <= 1) { rules = candidate; break; }
  }
  rules ||= shuffleLimited([...Array(Math.ceil(count / 2)).fill("color"), ...Array(Math.floor(count / 2)).fill("shape")], random, (rule) => rule, 3);
  const combinations = shuffleLimited(Array.from({ length: count }, (_, index) => index % 2 === 0
    ? { color_side: "left", shape_side: "right" }
    : { color_side: "right", shape_side: "left" }), random, (item) => `${item.color_side}-${item.shape_side}`, 3);
  const correctSides = balanceCorrect ? shuffleLimited(
    Array.from({ length: count }, (_, index) => index % 2 === 0 ? "left" : "right"), random, side => side, 3,
  ) : null;
  return rules.slice(0, count).map((rule, index) => {
    const correct = correctSides?.[index];
    const other = correct === "left" ? "right" : "left";
    const { color_side: colorSide, shape_side: shapeSide } = correctSides
      ? { color_side: rule === "color" ? correct : other, shape_side: rule === "shape" ? correct : other }
      : combinations[index];
    const previous = rules[index - 1] || null;
    return {
      trial_index: index + 1,
      current_rule: rule,
      previous_rule: previous,
      rule_transition: previous === null ? "initial" : previous === rule ? "repeat" : "switch",
      trial_type: previous === null ? "initial" : previous === rule ? "repeat" : "switch",
      color_side: colorSide,
      shape_side: shapeSide,
      stimulus_color: colorSide === "left" ? "amber" : "blue",
      stimulus_shape: shapeSide === "left" ? "circle" : "triangle",
      correct_target: rule === "color" ? colorSide : shapeSide,
      stimulus_id: `cardsort-${seed}-${index + 1}`,
    };
  });
}

const median = (values) => {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
};
const mean = (values) => values.length ? values.reduce((sum, value) => sum + value, 0) / values.length : null;
const sd = (values) => values.length > 1 ? Math.sqrt(values.reduce((sum, value) => sum + (value - mean(values)) ** 2, 0) / (values.length - 1)) : null;
const validEvents = (events) => events.filter((event) => event.is_scored && event.event_type !== "browser_tab_hidden");
const accuracy = (events) => events.length ? events.filter((event) => event.is_correct).length / events.length : null;
const validRtEvents = (events) => events.filter((event) => event.is_correct && Number.isFinite(event.reaction_time_ms) && event.reaction_time_ms >= 150 && event.reaction_time_ms <= 5000 && !event.is_timeout);
const rts = (events) => validRtEvents(events).map((event) => event.reaction_time_ms);
const responseCounts = (events) => ({ correct: events.filter((event) => event.is_correct).length, incorrect: events.filter((event) => event.response != null && !event.is_correct).length });

export function deriveFlankerFeatures(events) {
  const scored = validEvents(events);
  const congruent = scored.filter((event) => event.condition === "congruent");
  const incongruent = scored.filter((event) => event.condition === "incongruent");
  const correctRts = rts(scored), congruentRts = rts(congruent), incongruentRts = rts(incongruent);
  const average = mean(correctRts), variability = sd(correctRts), counts = responseCounts(scored);
  const qualityFlags = [];
  if (!correctRts.length) qualityFlags.push("insufficient_valid_reaction_times");
  if (!congruentRts.length || !incongruentRts.length) qualityFlags.push("insufficient_trials_for_congruency_rt_cost");
  return {
    attendx_flanker_accuracy_overall: accuracy(scored),
    attendx_flanker_accuracy_congruent: accuracy(congruent),
    attendx_flanker_accuracy_incongruent: accuracy(incongruent),
    attendx_flanker_median_rt_correct_ms: median(correctRts),
    attendx_flanker_mean_rt_correct_ms: average,
    attendx_flanker_rt_sd_correct_ms: variability,
    attendx_flanker_rt_cv: average && variability != null ? variability / average : null,
    attendx_flanker_congruency_rt_cost_ms: congruentRts.length && incongruentRts.length ? median(incongruentRts) - median(congruentRts) : null,
    attendx_flanker_congruency_accuracy_cost: accuracy(congruent) != null && accuracy(incongruent) != null ? accuracy(congruent) - accuracy(incongruent) : null,
    attendx_flanker_omission_rate: scored.length ? scored.filter((event) => event.is_omission).length / scored.length : null,
    attendx_flanker_omission_count: scored.filter((event) => event.is_omission).length,
    attendx_flanker_correct_response_count: counts.correct,
    attendx_flanker_incorrect_response_count: counts.incorrect,
    attendx_flanker_valid_trial_count: correctRts.length,
    attendx_flanker_scored_trial_count: scored.length,
    attendx_flanker_quality_flags: qualityFlags,
  };
}

export function deriveCardSortFeatures(events) {
  const scored = validEvents(events);
  const color = scored.filter((event) => event.current_rule === "color");
  const shape = scored.filter((event) => event.current_rule === "shape");
  const switches = scored.filter((event) => event.trial_type === "switch");
  const repeats = scored.filter((event) => event.trial_type === "repeat");
  const correctRts = rts(scored), switchRts = rts(switches), repeatRts = rts(repeats);
  const average = mean(correctRts), variability = sd(correctRts), counts = responseCounts(scored);
  const perseverative = switches.filter((event) => event.response === (event.previous_rule === "color" ? event.color_side : event.shape_side));
  const qualityFlags = [];
  if (!correctRts.length) qualityFlags.push("insufficient_valid_reaction_times");
  if (!switchRts.length || !repeatRts.length) qualityFlags.push("insufficient_trials_for_switch_cost");
  return {
    attendx_dccs_accuracy_overall: accuracy(scored),
    attendx_dccs_accuracy_color: accuracy(color),
    attendx_dccs_accuracy_shape: accuracy(shape),
    attendx_dccs_accuracy_switch: accuracy(switches),
    attendx_dccs_accuracy_repeat: accuracy(repeats),
    attendx_dccs_median_rt_correct_ms: median(correctRts),
    attendx_dccs_mean_rt_correct_ms: average,
    attendx_dccs_median_rt_switch_ms: median(switchRts),
    attendx_dccs_median_rt_repeat_ms: median(repeatRts),
    attendx_dccs_switch_cost_ms: switchRts.length && repeatRts.length ? median(switchRts) - median(repeatRts) : null,
    attendx_dccs_switch_accuracy_cost: accuracy(repeats) != null && accuracy(switches) != null ? accuracy(repeats) - accuracy(switches) : null,
    attendx_dccs_rt_sd_correct_ms: variability,
    attendx_dccs_rt_cv: average && variability != null ? variability / average : null,
    attendx_dccs_omission_rate: scored.length ? scored.filter((event) => event.is_omission).length / scored.length : null,
    attendx_dccs_omission_count: scored.filter((event) => event.is_omission).length,
    attendx_dccs_perseverative_error_count: perseverative.length,
    attendx_dccs_perseverative_error_rate: switches.length ? perseverative.length / switches.length : null,
    attendx_dccs_correct_response_count: counts.correct,
    attendx_dccs_incorrect_response_count: counts.incorrect,
    attendx_dccs_valid_trial_count: correctRts.length,
    attendx_dccs_scored_trial_count: scored.length,
    attendx_dccs_quality_flags: qualityFlags,
  };
}

export function deriveBehavioralFeatures(events) {
  const flankerEvents = events.filter((event) => event.task_name === "flanker");
  const cardEvents = events.filter((event) => event.task_name === "card_sort");
  return { ...deriveFlankerFeatures(flankerEvents), ...deriveCardSortFeatures(cardEvents) };
}

export function summarizeTaskQuality(events) {
  const scored = events.filter((event) => event.is_scored && event.event_type !== "browser_tab_hidden");
  return {
    scored_trial_count: scored.length,
    valid_responses: scored.filter((event) => event.response != null && !event.is_timeout).length,
    incorrect_responses: scored.filter((event) => event.response != null && !event.is_correct).length,
    omissions: scored.filter((event) => event.is_omission).length,
    timeouts: scored.filter((event) => event.is_timeout).length,
    anticipatory_responses: scored.filter((event) => event.anticipatory_response || (Number.isFinite(event.reaction_time_ms) && event.reaction_time_ms < 150)).length,
    invalid_or_anticipatory_rt_count: scored.filter((event) => event.anticipatory_response || (Number.isFinite(event.reaction_time_ms) && (event.reaction_time_ms < 150 || event.reaction_time_ms > 5000))).length,
    interruption_count: events.filter((event) => event.event_type === "browser_tab_hidden").length,
  };
}

export { median as medianValue, mean as meanValue, validRtEvents };
