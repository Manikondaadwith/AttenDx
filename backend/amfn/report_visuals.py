"""Compact descriptive artifacts derived from the same participant and pipeline."""
import csv
import io
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.special import expit

from .model import RECIPE, load_model
from report_eeg import TOTAL_POWER_HZ, condition_summary, eeg_pattern_groups

GROUP_KEYS = {"eeg": ("EEG_A",), "mri": ("MRI_VBM",), "cognition": ("BEH_E", "BEH_F")}


def build_reference(archive):
    """One mean per participant before calculating the development-only reference."""
    with ZipFile(archive) as z:
        ids = {r["participant_id"] for r in csv.DictReader(io.TextIOWrapper(z.open("DEVELOPMENT_ROSTER.csv")))}
        rows = csv.DictReader(io.TextIOWrapper(z.open("DEV_BASE_SCORES.csv")))
        groups = {key: [] for key in ids}
        for row in rows:
            if row["participant_id"] in groups:
                groups[row["participant_id"]].append([np.mean([float(row[k]) for k in group]) for group in GROUP_KEYS.values()])
    if len(groups) != 310 or not all(groups.values()):
        raise ValueError("Development reference is incomplete")
    values = np.mean([np.mean(groups[key], axis=0) for key in sorted(groups)], axis=0)
    return dict(zip(GROUP_KEYS, values.tolist()))


def attribution(result, reference):
    bundle = load_model()
    head = bundle["ensemble"]["heads"][RECIPE]
    cal = bundle["calibration"]["calibrators"][RECIPE]
    group_names = {frozenset(keys):name for name,keys in GROUP_KEYS.items()}
    order = [group_names[frozenset(keys)] for keys in head["groups"]]
    values = [np.mean([result["base"][key] for key in keys]) for keys in head["groups"]]
    x, ref = (np.clip(arr, 1e-5, 1-1e-5) for arr in (values, [reference[key] for key in order]))
    factor = cal["slope"] / (head["sd"] * cal["sd"])
    contrib = (x-ref) * head["weights"] * factor
    baseline = cal["slope"] * (((ref @ head["weights"] - head["mean"]) / head["sd"] - cal["mean"]) / cal["sd"]) + cal["intercept"]
    if not np.isclose(expit(baseline + sum(contrib)),result["score"],rtol=0,atol=2e-12):
        raise ValueError("Report contributions did not reconstruct the calibrated score")
    return {"unit":"calibrated log-odds", "reference":"Out-of-fold development mean",
            "baseline_log_odds":float(baseline), "values":dict(zip(order,contrib.tolist()))}


def load_reference():
    file = Path.home()/".local/state/attendx/model3-adapter/fusion-reference-v1.json"
    return json.loads(file.read_text()) if file.is_file() else None


def eeg_visuals(bundle, channels, qc):
    from .eeg_v8 import BANDS, MONTAGE
    pos = MONTAGE.get_positions()["ch_pos"]
    scale = max(np.linalg.norm(v[:2]) for v in pos.values())
    names = qc["metadata"]["raw_ch_names"]
    sensors = [{"id": name, "x":float(.5 + .44*pos[name][0]/scale), "y":float(.5 - .44*pos[name][1]/scale),
                "status":"accepted" if name in channels else "reference" if name=="Cz" else "excluded"} for name in names if name in pos]
    frequencies = np.asarray(bundle["freqs_hz"], dtype=float)
    selected = (frequencies>=.5)&(frequencies<=45)
    features = {"frequencies":frequencies[selected].tolist(), "bands":BANDS, "sensors":sensors, "conditions":{}}
    for condition in ("EO","EC"):
        power = np.asarray(bundle[condition+"_mean_psd"], dtype=float)
        if power.shape != (len(channels),len(frequencies)):
            continue
        lo, hi = TOTAL_POWER_HZ
        total = (frequencies>=lo)&(frequencies<=hi)
        individual = {}
        for channel, spectrum in zip(channels,power):
            if not np.isfinite(spectrum).all():
                continue
            denominator = np.trapezoid(spectrum[total],frequencies[total])
            absolute, relative = {}, {}
            for band,(lo,hi) in BANDS.items():
                mask = (frequencies>=lo)&((frequencies<=hi) if band=="beta" else (frequencies<hi))
                value = float(np.trapezoid(spectrum[mask],frequencies[mask])) if mask.sum() >= 2 else None
                absolute[band] = value*1e12 if value is not None else None
                relative[band] = float(value/denominator) if value is not None and denominator>0 else None
            individual[channel] = {"power":absolute, "relative":relative, "psd":(spectrum[selected]*1e12).tolist()}
        if individual:
            features["conditions"][condition] = individual
    features["summary"] = {condition: condition_summary(values, BANDS)
                           for condition, values in features["conditions"].items()}
    return features


def eeg_sensitivity(vector, base, stored_score):
    from .branches import CONTRACT
    from .model import fusion

    members = load_model()["ensemble"]["members"]

    def eeg_probability(values):
        return np.mean([item["eeg_a"].predict_proba(item["ep"].transform(values))[0, 1]
                        for item in members])

    current = fusion(base)[1].item()
    if (not np.isclose(eeg_probability(vector), base["EEG_A"], rtol=0, atol=2e-12)
            or not np.isclose(current, stored_score, rtol=0, atol=2e-12)):
        raise ValueError("EEG sensitivity did not reproduce the original score")
    estimates = []
    for label, indices in eeg_pattern_groups(CONTRACT["eeg_features"]).items():
        if not np.isfinite(vector[0, indices]).any():
            continue
        masked = vector.copy()
        masked[0, indices] = np.nan
        alternate = fusion({**base, "EEG_A": eeg_probability(masked)})[1].item()
        estimates.append({"label": label, "delta": current - alternate})
    return {"method": "frozen_feature_omission", "condition": "EC",
            "reference": "Each pattern is treated as missing using the fitted EEG imputation and missingness flags. Other inputs stay fixed.",
            "unit": "combined model score units",
            "patterns": sorted(estimates, key=lambda row: abs(row["delta"]), reverse=True)}


def voxel_indices(flat):
    return np.stack(np.unravel_index(flat,(57,69,57)),axis=-1)*2


def mri_attribution(voxels, metadata):
    values = {}
    z = np.asarray(metadata,float).reshape(1,6)
    members = load_model()["ensemble"]["members"]
    for member in members:
        model = member["vb"]
        indices = model["mask"][model["sel"]]
        meta = model["zs"].transform(z)
        original = voxels[indices].reshape(1,-1).astype(float)
        if model["coef"] is not None:
            original -= meta @ model["coef"].T + model["intercept"]
        transformed = np.clip(model["xs"].transform(original),-6,6)
        lr = model["model"]
        terms = (.35 if model["joint"] else 1)*transformed[0]*lr.coef_[0,:len(indices)]
        baseline = float(lr.intercept_[0] + (meta @ lr.coef_[0,len(indices):]).item()) if model["joint"] else float(lr.intercept_[0])
        total = terms.sum()
        design = np.c_[.35*transformed,meta] if model["joint"] else transformed
        if not np.isclose(expit(baseline+total),lr.predict_proba(design)[0,1],atol=1e-12,rtol=0):
            raise ValueError("Voxel contributions failed to reconstruct the fitted branch")
        ratio = (expit(baseline+total)-expit(baseline))/total if abs(total)>1e-12 else expit(baseline)*expit(-baseline)
        for index,value in zip(indices,terms*ratio*.25/len(members)):
            values[int(index)] = values.get(int(index),0)+float(value)
    return [[*coord.tolist(),values[index]] for index,coord in zip(values,voxel_indices(list(values)))]


def behavior_summary(behavior):
    from statistics import median
    groups = {}
    for key in ("impulsive","sustained"):
        trials = behavior[key]
        outcomes = [trial["outcome"] for trial in trials]
        hits, misses, fa, cr = map(outcomes.count,("hit","miss","false alarm","correct rejection"))
        rt = [t["rt"] for t in trials if t["outcome"]=="hit" and t["rt"] is not None and t["rt"]>0]
        groups[key] = {"hit_rate":hits/(hits+misses) if hits+misses else None,
                       "false_alarm_rate":fa/(fa+cr) if fa+cr else None,
                       "median_reaction_time":median(rt) if rt else None, "trials":len(trials)}
    return {"attention":groups, "time_unit":"source units (consistent with ms)", "provenance":"Original HBN task records"}
