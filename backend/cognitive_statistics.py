"""Descriptive summaries for completed browser-task events."""
from math import isfinite
from statistics import NormalDist, median, stdev


def ratio(count, total):
    return count / total if total else None


def median_or_none(values):
    return median(values) if values else None


def response_time(event):
    value = event.get("reaction_time_ms")
    return value if type(value) in (float, int) and isfinite(value) else None


def accuracy_summary(events, name):
    flanker = name == "flanker"
    prefix = "attendx_flanker_" if flanker else "attendx_dccs_"
    axes = ("condition", "congruent", "incongruent") if flanker else ("trial_type", "repeat", "switch")
    field, first, second = axes
    trials = [event for event in events if event.get("task_name") == name]

    def accuracy(block):
        if any(event.get("expected_response") is None for event in block):
            return None
        return ratio(sum(correct(event) for event in block), len(block))

    def correct(event):
        expected = event.get("expected_response")
        return expected is not None and event.get("response") == expected and event.get("is_correct") is True

    def times(block):
        return [value for event in block if correct(event)
                and not event.get("is_timeout") and (value := response_time(event)) is not None and 150 <= value <= 5000]

    left = [event for event in trials if event.get(field) == first]
    right = [event for event in trials if event.get(field) == second]
    correct_times = times(trials)
    left_time, right_time = median_or_none(times(left)), median_or_none(times(right))
    missing_expected = accuracy(trials) is None
    cost_key = "congruency_rt_cost_ms" if flanker else "switch_cost_ms"
    values = {"accuracy_overall": accuracy(trials), "accuracy_" + first: accuracy(left),
              "accuracy_" + second: accuracy(right),
              "median_rt_correct_ms": median_or_none(correct_times),
              cost_key: right_time - left_time if left_time is not None and right_time is not None else None,
              "omission_count": sum(event.get("response") is None for event in trials) if not missing_expected else None,
              "correct_response_count": sum(correct(event) for event in trials) if not missing_expected else None,
              "valid_trial_count": len(correct_times), "scored_trial_count": len(trials),
              "quality_flags": [] if correct_times else ["insufficient_valid_reaction_times"]}
    if not flanker:
        eligible = [event for event in right if event.get("previous_rule") in ("color", "shape")]
        values["perseverative_error_count"] = sum(
            event.get("response") is not None and event["response"] == event.get(event["previous_rule"] + "_side")
            for event in eligible
        ) if eligible else None
    return {prefix + key: value for key, value in values.items()}


def attention_summary(events):
    targets = [event for event in events if event.get("stimulus_position") == "upper"]
    non_targets = [event for event in events if event.get("stimulus_position") == "lower"]
    hits = [event for event in targets if event.get("outcome") == "hit"]
    omissions = sum(event.get("outcome") == "omission" for event in targets)
    false_alarms = sum(event.get("outcome") == "false_alarm" for event in non_targets)
    rejections = sum(event.get("outcome") == "correct_rejection" for event in non_targets)
    times = [value for event in hits if event.get("response_type") and (value := response_time(event)) is not None and value >= 0]
    rates_valid = len(hits) + omissions == len(targets) and false_alarms + rejections == len(non_targets)
    dprime = None
    if rates_valid and targets and non_targets:
        normal = NormalDist()
        dprime = normal.inv_cdf((len(hits) + 0.5) / (len(targets) + 1)) - normal.inv_cdf((false_alarms + 0.5) / (len(non_targets) + 1))
    return {"validTrials": len(targets) + len(non_targets),
            "targets": len(targets), "nonTargets": len(non_targets),
            "hits": len(hits), "omissions": omissions, "falseAlarms": false_alarms, "correctRejections": rejections,
            "hitRate": ratio(len(hits), len(targets)) if len(hits) + omissions == len(targets) else None,
            "falseAlarmRate": ratio(false_alarms, len(non_targets)) if false_alarms + rejections == len(non_targets) else None,
            "medianReactionTimeMs": median_or_none(times),
            "reactionTimeStandardDeviationMs": stdev(times) if len(times) > 1 else None,
            "signalDetection": {"dPrime": dprime}}


def summarize(events):
    scored = [event for event in events if event.get("trial_valid") is True and event.get("is_scored") is True]
    attention = [event for event in scored if event.get("task_name") == "saat"]
    conditions = ("sustained_attention", "inhibitory_control")
    return {"saat": {"totals": attention_summary(attention),
                     "conditions": {name: attention_summary([event for event in attention if event.get("condition") == name])
                                    for name in conditions}},
            **{name: accuracy_summary(scored, name) for name in ("flanker", "card_sort")}}
