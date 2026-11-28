"""Experimental magnitude scoring. This module never grants Model 3 eligibility."""
import json
import math
from pathlib import Path
from statistics import median

ARTIFACT = Path.home()/".local/state/attendx/model3-adapter/hbn-r11-dev310-nih-scale-v1.json"


def experimental_composite(events, task_name):
    count = {"flanker":20, "card_sort":30}[task_name]
    scored = [e for e in events if e.get("task_name")==task_name and e.get("trial_valid") is True
              and e.get("is_scored") is True and not e.get("is_practice")]
    if len(scored)!=count:
        return None
    correct = [e for e in scored if e.get("is_correct") is True and e.get("response")==e.get("expected_response")]
    accuracy = len(correct)/count
    times = [e.get("reaction_time_ms") for e in correct if task_name=="card_sort" or e.get("condition")=="incongruent"]
    times = [t for t in times if isinstance(t,(int,float)) and 100<=t<=10000]
    rt = median(times) if len(times)>=2 else None
    speed = 0
    if accuracy>=.8 and rt is not None:
        bounded = min(3000,max(500,rt))
        speed = 5*(1-math.log(bounded/500)/math.log(3000/500))
    return {"accuracy":accuracy, "correct":len(correct), "scored":count, "median_selected_rt_ms":rt,
            "eligible_rt_count":len(times), "computed":accuracy*5+speed,
            "speed_included":rt is not None and accuracy>=.8}


def estimate_original_scale(data, task_name, age, computed):
    """Evaluate the reproduction on known source semantics without clipping."""
    item=data["exports"][task_name]
    x=[age,computed]
    if any(not math.isfinite(v) or not lower<=v<=upper for v,lower,upper in zip(x,item["min"],item["max_input"])):
        return None
    if any(a*age+b*computed+c>1e-8 for a,b,c in item.get("domain_equations",[])):
        return None
    x=[(v-m)/s for v,m,s in zip(x,item["mean"],item["scale"])]
    polynomial=[math.prod(v**p for v,p in zip(x,power)) for power in item["powers"]]
    terms=[(v-m)/s*c for v,m,s,c in zip(polynomial,item["poly_mean"],item["poly_scale"],item["coef"])]
    return float(sum(terms)+item["intercept"])


def summarize_research(events, age=None):
    result = {"scoring":"attendx-two-vector-experimental-v1", "model_compatible":False,
            "reason":"Browser stimuli and timing have no paired calibration against original HBN measurements.",
            "flanker":experimental_composite(events,"flanker"),"card_sort":experimental_composite(events,"card_sort")}
    if age is not None and ARTIFACT.is_file():
        try:
            artifact=json.loads(ARTIFACT.read_text())
            result["illustrative_scale_estimates"] = {
                key: estimate_original_scale(artifact,key,age,result[key]["computed"]) if result[key] else None
                for key in ("flanker","card_sort")}
            result["adapter_version"] = artifact["version"]
            result["assessment_age"] = age
            result["estimate_status"] = "unvalidated_cross_platform_transfer"
        except (ValueError,OSError,KeyError):
            pass
    return result


def convert_verified_computed_source(claims):
    from os import getenv
    if getenv("ATTENDX_EXPERIMENTAL_SCORE_ADAPTER")!="1":
        raise ValueError("The experimental computed-score route is disabled")
    record=dict(claims["behavior"])
    computed=claims["original_computed_scores"]
    if set(computed)!={"flanker","card_sort"}:
        raise ValueError("Both original computed task scores are required")
    artifact=json.loads(ARTIFACT.read_text())
    for key,target in (("flanker","NIH7_Flanker"),("card_sort","NIH7_Card")):
        if type(computed[key]) not in (int,float) or not (0<=computed[key]<=10):
            raise ValueError("Original computed score must be numeric on the 0–10 scale")
        value=estimate_original_scale(artifact,key,record["age"],computed[key])
        if value is None or value<=0:
            raise ValueError("Original score falls outside the fitted domain")
        record[target]=value
    return record, {"kind":"estimated_from_original_computed_scores","adapter_version":artifact["version"],
                    "assessment_age":record["age"],"computed":computed,"domain":"within_development_support"}
