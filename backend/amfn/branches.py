"""Numerical inference over verified, preprocessed research measurements."""
import json
import numpy as np
from scipy.special import ndtri, expit
from scipy.linalg import solve_triangular
from .model import ROOT, load_model, fusion, SHA, CONFIG, THRESHOLD

CONTRACT = json.loads((ROOT / "source_reference/model3_contract.json").read_text())


def eeg_vector(features):
    x = np.array([features[k] for k in CONTRACT["eeg_features"]], dtype=float)
    if str(features["posterior_EC_IAF_fit_ok"]).lower() not in ("true", "1", "yes"):
        x[33:35] = np.nan
    if np.isinf(x).any() or not np.isfinite(x).any():
        raise ValueError("Invalid EEG measurements")
    return x.reshape(1, 37)


def behavior_values(record, branch):
    if record["protocol"] != "HBN_ACE_SAAT" or record["rt_representation"] != "original_HBN_source":
        raise ValueError("Original HBN SAAT measurements required")
    for condition in ("sustained", "impulsive"):
        trials = record[condition]
        if len(trials) != 40 or any(t["outcome"] not in ("hit", "miss", "false alarm", "correct rejection") for t in trials):
            raise ValueError("Incomplete SAAT block")
    trials = record["impulsive"]
    outcomes = np.array([t["outcome"] for t in trials])
    h, m, fa, cr = [int(np.sum(outcomes == k)) for k in ("hit","miss","false alarm","correct rejection")]
    prior = branch["psych"]["impulsive"]
    strength = branch["recipe"]["strength"]
    zh = ndtri((h + strength * prior["hit"]) / (h+m+strength))
    zf = ndtri((fa + strength * prior["false"]) / (fa+cr+strength))
    rt = np.array([t["rt"] for t in trials], float)
    z = np.clip(np.log(rt[(outcomes=="hit") & np.isfinite(rt) & (rt>0)]), prior["lo"], prior["hi"])
    n = len(z) + strength
    mu = (z.sum() + strength*prior["mu"]) / n
    second = ((z*z).sum() + strength*(prior["var"]+prior["mu"]**2)) / n
    slow = ((z>prior["tail"]).sum() + strength*prior["tail_p"]) / n
    values = dict(zip(CONTRACT["behavior_psy"], [zh-zf, -.5*(zh+zf), mu, np.log(np.sqrt(max(second-mu*mu,1e-6))), slow]))
    for k in CONTRACT["behavior_nih"]:
        if not np.isfinite(record[k]) or record[k]<=0:
            raise ValueError("Verified NIH measurements are required")
        values[k] = record[k]
    age = np.array([[record["age"]]],float)
    if not np.isfinite(age).all() or age.item()<=0:
        raise ValueError("Invalid age")
    prep = branch["pre"]
    columns = []
    for name, item in zip(prep["cols"], prep["items"]):
        value = np.clip(values[name], item["lo"], item["hi"])
        if item["mu"] is not None:
            value -= item["mu"].predict(age).item()
            if item["scale"] is not None:
                value /= item["global_sd"] * np.sqrt(np.clip(item["scale"].predict(age).item(),.25,4))
        columns.append(value)
    return prep["scaler"].transform([columns])


def behavior_probability(record, branch):
    x = behavior_values(record, branch)
    model = branch["model"]
    if model["kind"]=="LR":
        return model["model"].predict_proba(x)[0,list(model["model"].classes_).index(1)]
    if model["kind"]!="RDA":
        raise ValueError("Unexpected behavioral classifier")
    scores = []
    for mean, chol in zip(model["means"],model["chol"]):
        z = solve_triangular(chol,(x-mean).T,lower=True)
        scores.append(-.5*(z*z).sum()-np.log(np.diag(chol)).sum())
    return expit(scores[1]-scores[0])


def predict_preprocessed(features, vector, metadata, behavior):
    eeg = eeg_vector(features)
    z = np.asarray(metadata,float).reshape(1,6)
    voxels = np.asarray(vector)
    if voxels.shape!=(224181,) or not np.isfinite(voxels).all() or not np.isfinite(z).all():
        raise ValueError("Invalid VBM representation")
    if z[0,0]!=behavior["age"] or not np.isclose(z[0,1],z[0,0]**2):
        raise ValueError("Assessment metadata mismatch")
    members=[]
    for member in load_model()["ensemble"]["members"]:
        vb=member["vb"]
        indices = vb["mask"][vb["sel"]]
        if indices.shape != (256,):
            raise ValueError("Unexpected Model 3 voxel selection")
        candidate = voxels[indices].reshape(1, -1).astype(float)
        meta=vb["zs"].transform(z)
        if vb["coef"] is not None:
            candidate -= meta @ vb["coef"].T + vb["intercept"]
        image=np.clip(vb["xs"].transform(candidate),-6,6)
        voxel_score=vb["model"].predict_proba(np.c_[.35*image,meta] if vb["joint"] else image)[0,1]
        meta_score=member["vm"].predict_proba(member["vs"].transform(z))[0,1]
        eeg_input = member["ep"].transform(eeg)
        if eeg_input.shape != (1, 74):
            raise ValueError("Unexpected Model 3 EEG transformation size")
        row={"EEG_A":member["eeg_a"].predict_proba(eeg_input)[0,1],
             "MRI_metadata":meta_score,"MRI_voxel_metadata":voxel_score,"MRI_VBM":.75*meta_score+.25*voxel_score}
        for key,recipe in CONTRACT["behavior_recipes"].items():
            row[key]=behavior_probability(behavior,member["beh"][recipe])
        members.append({k:float(v) for k,v in row.items()})
    base={k:float(np.mean([r[k] for r in members])) for k in CONTRACT["base_keys"]}
    raw,score,margin,decision=fusion(base)
    return dict(schema_version=1,configuration=CONFIG,model_sha256=SHA,members=members,base=base,
                behavioral_score=(base["BEH_E"]+base["BEH_F"])/2,raw_score=raw.item(),score=score.item(),
                threshold=THRESHOLD,margin=margin.item(),decision="ADHD" if decision.item() else "NoDX")
