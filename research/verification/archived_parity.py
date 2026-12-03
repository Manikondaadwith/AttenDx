"""Aggregate-only parity check for the checksum-pinned AttenDx research archives.

Runs no training, no network operations, no production requests. The MRI voxel
test is synthetic. Never pass untrusted files to the frozen checkpoint reader.
"""
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import warnings
from zipfile import ZipFile

import numpy as np
import pandas as pd
from joblib.numpy_pickle import NumpyUnpickler, _validate_fileobject_and_memmap
from scipy.linalg import solve_triangular
from scipy.special import expit, ndtri
from sklearn import __version__ as SKLEARN
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.metrics import average_precision_score, matthews_corrcoef, roc_auc_score

MODEL_SHA = "bc642ddef9dc37de4f7c4d67103c5e906a4a8e46dc5a08b299a558bd578ce76c"
NOTEBOOK_SHA = "570acd60505f725ec6f115c6e3fbe0a5895afde40394afcb7a6dd75a5852b5fa"
CONFIG = "SHRINK__EEG_A__MRI_VBM__BEH_E+BEH_F@@BALANCED"
RECIPE = CONFIG.split("@@")[0]
THRESHOLD = 0.8233600276082677
RAW_THRESHOLD = -0.5979124618052899
BEH_COLUMNS = ["impulsive_P_" + c for c in ("dprime", "criterion", "logrt", "logrt_sd", "slow")]
NIH_COLUMNS = ["NIH7_Flanker", "NIH7_Card"]
BRANCHES = ("FOCUS_IMP_NIH2_norm_RDA", "STRICT_EXPERT_IMP")
TOL = 2e-10


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


class Opaque:
    """Opaque Python/Torch object, never evaluated by this checker."""
    def __init__(self, *args, **kwargs):
        pass

    def __setstate__(self, state):
        pass


# Explicitly approved non-numeric Torch/legacy instances are replaced with
# inert objects; the scikit-learn model states are loaded with their original
# serialization version. The full checkpoint is SHA-gated first.
OPAQUE = {
    ("__main__", name) for name in
    ("EEGResidualNet", "MRIResidualNet", "Prep", "ResidualMRI", "TorchClassifier", "TrainFoldPrep")
} | {
    ("torch._utils", "_rebuild_parameter"),
    ("torch._utils", "_rebuild_tensor_v2"),
    ("torch.nn.modules.activation", "Tanh"),
    ("torch.nn.modules.container", "Sequential"),
    ("torch.nn.modules.dropout", "Dropout"),
    ("torch.nn.modules.linear", "Linear"),
    ("torch.storage", "_load_from_bytes"),
}


class FrozenNumericUnpickler(NumpyUnpickler):
    def find_class(self, module, name):
        if (module, name) in OPAQUE:
            return Opaque
        if module == "__main__" or module.startswith("torch"):
            raise RuntimeError("Unexpected class in frozen checkpoint")
        return super().find_class(module, name)


def load_frozen(raw):
    require(SKLEARN == "1.6.1", "Use scikit-learn 1.6.1 for the archived checkpoint")
    require(hashlib.sha256(raw).hexdigest() == MODEL_SHA, "Frozen checkpoint fingerprint mismatch")
    with _validate_fileobject_and_memmap(io.BytesIO(raw), "frozen-checkpoint", None) as (stream, _):
        with warnings.catch_warnings():
            warnings.simplefilter("error", InconsistentVersionWarning)
            return FrozenNumericUnpickler("frozen-checkpoint", stream, True).load()


def select_functions(text, filenames, env):
    # Only verified, local checkout functions or explicitly pinned notebook
    # cells, not notebook setup, private data loader, or training entry points.
    tree = ast.parse(text)
    defs = [s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name in filenames]
    require({d.name for d in defs} == set(filenames), "Expected numerical functions missing")
    module = ast.Module(body=defs, type_ignores=[])
    exec(compile(module, "<selected-numerics>", "exec"), env)
    return env


def prediction_rows(archive, name):
    pieces = []
    with archive.open(name) as source:
        for chunk in pd.read_csv(source, compression="gzip", chunksize=65_536):
            part = chunk.loc[chunk.config_id.eq(CONFIG), ["participant_id", "target", "score", "threshold", "margin", "repeat"]]
            if len(part):
                pieces.append(part)
    require(bool(pieces), "Selected configuration not present in archived rows")
    return pd.concat(pieces, ignore_index=True)


def metrics(target, score, predicted):
    y, p = np.asarray(target, dtype=bool), np.asarray(predicted, dtype=bool)
    tn, fp, fn, tp = (int(m.sum()) for m in (~y & ~p, ~y & p, y & ~p, y & p))
    sens, spec = tp / (tp + fn), tn / (tn + fp)
    f1, f1n = 2 * tp / (2 * tp + fp + fn), 2 * tn / (2 * tn + fp + fn)
    return dict(TN=tn, FP=fp, FN=fn, TP=tp, AUC=float(roc_auc_score(y, score)),
                PR_AUC=float(average_precision_score(y, score)), ACC=(tp + tn) / len(y),
                BA=(sens + spec) / 2, SENS=sens, SPEC=spec, MIN_SS=min(sens, spec),
                SS_GAP=abs(sens - spec), PRECISION=tp / (tp + fp), NPV=tn / (tn + fn),
                F1=f1, F1_NODX=f1n, MACRO_F1=(f1 + f1n) / 2,
                MCC=float(matthews_corrcoef(y,p)), BRIER=float(np.mean((score-y)**2)))


def archive_metrics(archive, bundle, model_src):
    manifest = json.loads(archive.read("FROZEN_BEFORE_TEST.json"))
    idx = manifest["configurations"].index(CONFIG)
    require(manifest["model_sha256"] == MODEL_SHA and manifest["ensemble_members"] == 8
            and manifest["probability_thresholds"][idx] == THRESHOLD
            and manifest["raw_thresholds"][idx] == RAW_THRESHOLD, "Frozen manifest threshold mismatch")
    serving = select_functions(model_src, ("fusion", "decisions"),
                               dict(np=np, expit=expit, load_model=lambda: bundle, RECIPE=RECIPE,
                                    THRESHOLD=THRESHOLD, RAW_THRESHOLD=RAW_THRESHOLD))
    head = bundle["ensemble"]["heads"][RECIPE]
    c = bundle["calibration"]["calibrators"][RECIPE]
    w = head["weights"]
    require(np.min(w)>=.05 and abs(np.sum(w)-1)<1e-12 and c["slope"]>0, "Unexpected frozen fusion constraints")
    b = pd.read_csv(archive.open("TEST_BASE_SCORES.csv"))
    t = prediction_rows(archive,"TEST_PREDICTIONS.csv.gz")
    joined = t.merge(b, on=["participant_id","target"], validate="one_to_one")
    require(len(t) == len(b) == len(joined) == 80, "Historical rows do not match")
    raw, score, margin, predicted = serving["fusion"]({k: joined[k].to_numpy() for g in head["groups"] for k in g})
    group = np.column_stack([joined[list(keys)].mean(axis=1) for keys in head["groups"]])
    expected_raw = (np.clip(group, 1e-5, 1-1e-5)@w-head["mean"])/head["sd"]
    expected_score = expit(c["slope"]*((expected_raw-c["mean"])/c["sd"])+c["intercept"])
    err = float(np.max(np.abs(score-joined.score)))
    require(err <= TOL and np.max(np.abs(raw-expected_raw)) <= TOL and
            np.max(np.abs(score-expected_score)) <= TOL, "Archived historical score mismatch")
    require(np.array_equal(predicted,joined.margin.to_numpy()>=0), "Archived decision mismatch")
    probe = np.array([np.nextafter(RAW_THRESHOLD,-np.inf),RAW_THRESHOLD,np.nextafter(RAW_THRESHOLD,np.inf)])
    _, tie = serving["decisions"](np.repeat(THRESHOLD,3),probe)
    require(np.array_equal(tie,[False,True,True]), "Raw-cutoff exact-tie behavior changed")

    d = prediction_rows(archive,"DEV_OUTER_PREDICTIONS.csv.gz")
    require(len(d)==620 and not d.duplicated(["participant_id","repeat"]).any(), "Development repeat structure changed")
    g = d.groupby(["participant_id","target"],as_index=False).agg(score=("score","mean"),margin=("margin","mean"),n=("repeat","count"))
    require(len(g)==310 and g.n.eq(2).all(),"Expected both held-out repeats")
    require(not (set(g.participant_id)&set(joined.participant_id)), "Cohort overlap")
    recalculated = {"development": metrics(g.target,g.score,g.margin>=0),
                    "historical": metrics(joined.target,score,predicted)}
    errors={}
    for kind, path in (("development","DEV_METRICS.csv"), ("historical","TEST_METRICS.csv")):
        table=pd.read_csv(archive.open(path))
        row=table.loc[table.config_id.eq(CONFIG)]
        require(len(row)==1, "Selected aggregate row missing")
        result=recalculated[kind]
        errors[kind]=float(max(abs(v-float(row.iloc[0][k])) for k,v in result.items()))
        require(errors[kind] <= TOL, "Archived aggregate metric mismatch")
    return dict(development_heldout_rows=len(d), development_unique=len(g), historical_rows=len(t),
                historical_score_max_abs_delta=err, historical_decisions_matched=int(len(t)),
                tie_rule="below, at and above head-standardized tie cutoff checked",
                max_metric_abs_delta=errors, metrics=recalculated)


def behavior_numeric(base, bundle, archived_src, branches_src):
    with np.load(io.BytesIO(base.read("DEVELOPMENT_HIT_LOGRT.npz")),allow_pickle=False) as payload:
        check_ids=payload["participant_id"]
        logrt=payload["logrt"]
    frame=pd.read_csv(base.open("DEVELOPMENT_BEHAVIOR_FEATURES.csv")).set_index("participant_id").loc[check_ids].reset_index()
    require(logrt.shape==(310,2,40) and len(frame)==310 and not frame.participant_id.duplicated().any(),
            "Archived SAAT trial matrix shape or roster mismatch")
    all_ids=set(bundle["ensemble"]["training_ids"])
    require(set(frame.participant_id)==all_ids, "Archived original-source behavior cohort mismatch")
    hits=frame[["sustained_h","impulsive_h"]].to_numpy()
    require(np.array_equal(np.isfinite(logrt).sum(axis=2), hits), "Recorded hit-log-RT counts do not match archived outcomes")
    original=select_functions(archived_src,("psych_transform","pre_values","pre_predict","model_predict"),
                              dict(np=np, ndtri=ndtri, expit=expit, solve_triangular=solve_triangular,
                                   TRIALS=dict(zip(frame.participant_id,logrt))))
    serving=select_functions(branches_src,("behavior_values","behavior_probability"),
                              dict(np=np, ndtri=ndtri, expit=expit, solve_triangular=solve_triangular,
                                   CONTRACT={"behavior_psy":BEH_COLUMNS,"behavior_nih":NIH_COLUMNS}))
    records=[]
    names=("sustained","impulsive")
    for i,row in enumerate(frame.to_dict(orient="records")):
        r={"protocol":"HBN_ACE_SAAT","rt_representation":"original_HBN_source","age":row["age"],
           **{k:row[k] for k in NIH_COLUMNS}}
        for j, cond in enumerate(names):
            z=logrt[i,j][np.isfinite(logrt[i,j])]
            outcomes=("hit","miss","false alarm","correct rejection")
            block=[{"outcome":outcomes[0],"rt":float(np.exp(v))} for v in z]
            for outcome, countname in zip(outcomes[1:],("m","fa","cr")):
                block.extend({"outcome":outcome,"rt":np.nan} for _ in range(int(row[f"{cond}_{countname}"])))
            require(len(block)==40, "Archived SAAT count reconstruction failed")
            r[cond]=block
        records.append(r)
    checks={}
    for key in BRANCHES:
        feature_err, score_err, orig_all, new_all = [], [], [], []
        for member in bundle["ensemble"]["members"]:
            branch=member["beh"][key]
            original_input=original["pre_predict"](branch["pre"],original["psych_transform"](branch["psych"],frame,branch["recipe"]["strength"]))
            current_input=np.concatenate([serving["behavior_values"](r,branch) for r in records],axis=0)
            o=original["model_predict"](branch["model"],original_input)
            q=np.asarray([serving["behavior_probability"](r,branch) for r in records])
            feature_err.append(float(np.max(np.abs(original_input-current_input))))
            score_err.append(float(np.max(np.abs(o-q))))
            orig_all.append(o);new_all.append(q)
        maximal_features, maximal_scores = max(feature_err), max(score_err)
        require(maximal_features<=TOL and maximal_scores<=TOL, "Behavioral feature or probability parity mismatch")
        checks[key if key == BRANCHES[0] else "attention_only"] = dict(
            feature_max_abs_delta=maximal_features, probability_max_abs_delta=maximal_scores,
            mean_of_8_max_abs_delta=float(np.max(np.abs(np.mean(orig_all,axis=0)-np.mean(new_all,axis=0)))))
    # Public report descriptions use classifier labels rather than trial aliases.
    checks["attention_plus_executive_function"] = checks.pop(BRANCHES[0])
    return dict(cases=len(records), fitted_members=8, transforms_per_classifier=len(records)*8,
                recovered_inputs="archived outcome counts, hit log RT arrays, age and original NIH values",
                limitations="Reconstructed count/order-independent input, not original trial order or held-out performance",
                classifiers=checks)


def mri_synthetic(bundle, research_source, branches_src):
    reference=select_functions(research_source,("vbm_predict",),dict(np=np))["vbm_predict"]
    # Use the numerical serving statements from the exact checked-in function.
    name="predict_preprocessed"
    function=next(n for n in ast.parse(branches_src).body if isinstance(n,ast.FunctionDef) and n.name==name)
    for_loop=next(n for n in function.body if isinstance(n,ast.For))
    vb_nodes=[]
    for node in for_loop.body:
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name) and node.targets[0].id=="eeg_input":
            break
        vb_nodes.append(node)
    scope=dict(np=np)
    compiled=compile(ast.Module(body=vb_nodes,type_ignores=[]),"<serving-mri-numerics>","exec")
    rng=np.random.default_rng(20261124)
    a=rng.uniform(0,.8,size=(113,137,113)).astype("float32")
    x=np.maximum(a[::2,::2,::2],0).ravel()
    require(x.shape==(224181,), "Archived voxel grid contract changed")
    X=np.stack([x,np.roll(x,251),np.roll(x,657)])
    # Valid-sized synthetic metadata vectors, not measurements from a real case.
    Z=np.array([[11.,121.,0.,0.,0.,7.2],[15.,225.,1.,1.,0.,7.1],[10.,100.,0.,0.,1.,7.3]])
    research, runtime=[],[]
    for member in bundle["ensemble"]["members"]:
        vb=member["vb"]
        indices=vb["mask"][vb["sel"]]
        require(indices.shape==(256,) and len(set(indices))==256 and int(indices.min())>=0 and
                int(indices.max())<224181 and vb["model"].n_features_in_==262 and member["vm"].n_features_in_==6,
                "Archived MRI selector or classifier dimensions changed")
        vmeta=member["vm"].predict_proba(member["vs"].transform(Z))[:,1]
        research.append(.75*vmeta+.25*reference(vb,X,Z))
        values=[]
        for row,z in zip(X,Z):
            env={**scope,"member":member,"voxels":row,"z":z.reshape(1,6)}
            exec(compiled,env)
            values.append(.75*env["meta_score"]+.25*env["voxel_score"])
        runtime.append(values)
    member_err=float(np.max(np.abs(np.asarray(research)-np.asarray(runtime))))
    ensemble_err=float(np.max(np.abs(np.mean(research,axis=0)-np.mean(runtime,axis=0))))
    require(member_err<=TOL and ensemble_err<=TOL, "Synthetic voxel-score parity mismatch")
    return dict(synthetic_volumes=len(X), fitted_members=8, voxel_values=len(x),
                selected_voxels_per_member=256, member_blend_max_abs_delta=member_err,
                mean_of_8_max_abs_delta=ensemble_err)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ultimate-archive",type=Path,required=True)
    ap.add_argument("--behavior-archive",type=Path,required=True)
    ap.add_argument("--source-notebook",type=Path,required=True)
    ap.add_argument("--repository",type=Path,default=Path(__file__).resolve().parents[2])
    args=ap.parse_args()
    notebook=args.source_notebook.read_bytes()
    require(hashlib.sha256(notebook).hexdigest()==NOTEBOOK_SHA,"Original research notebook fingerprint mismatch")
    archived_src="".join(json.loads(notebook)["cells"][31]["source"])
    branches_src=(args.repository/"backend/amfn/branches.py").read_text()
    model_src=(args.repository/"backend/amfn/model.py").read_text()
    with ZipFile(args.ultimate_archive) as ultimate, ZipFile(args.behavior_archive) as base:
        bundle=load_frozen(ultimate.read("FINAL_ENSEMBLE.joblib"))
        require(len(bundle["ensemble"]["members"])==8,"Archived ensemble size mismatch")
        report=dict(archived_scores=archive_metrics(ultimate,bundle,model_src),
                    archived_behavior=behavior_numeric(base,bundle,archived_src,branches_src),
                    synthetic_mri=mri_synthetic(bundle,archived_src,branches_src))
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        # Avoid printing dataframe contents, private paths or participant rows.
        raise SystemExit(str(exc))
