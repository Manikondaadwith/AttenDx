# Execution adaptation of the verified historical ULTIMATE_FUSION_SOURCE.py.
# Scientific calculations and archival output schemas are unchanged.
from pathlib import Path
import sys

if __name__ != "__main__":
    raise RuntimeError("Run this source as a script; do not import it.")

RESEARCH_FUSION_SOURCE = Path(__file__).resolve()
RESEARCH_BASE_SOURCE = RESEARCH_FUSION_SOURCE.parents[1] / "base" / "training_source.py"
sys.path.insert(0, str(RESEARCH_BASE_SOURCE.parent))
from training_path_config import parse_config
RESEARCH_SETTINGS = parse_config(RESEARCH_FUSION_SOURCE.parents[2], allow_resume=True)

# =====================================================================
# HBN STRICT310 — FINAL ENSEMBLE FUSION + NESTED CALIBRATION
#
# EEG_A + EEG_B retained
# All 18 original trimodal combinations
# All 147 within-modality subset combinations
#
# Repeated base-model ensembles
# Nested ensemble-level calibration
# Probability / logit / rank / standardized / calibrated fusion
# Regularized convex weighting
# Pairwise AUC optimization
# Ridge stacking / residual MLP
# Bootstrap-stabilized decision thresholds
#
# Complete development + retrospective test metrics
# Checkpointing, reproducibility assets, matched ablations
#
# NO TEST-BASED SELECTION OR ADDITIONAL PARTICIPANT EXCLUSIONS
# =====================================================================

import os
import gc
import json
import time
import hashlib
import zipfile
import itertools
import joblib
import numpy as np
import pandas as pd

from pathlib import Path
from datetime import datetime, timezone
from scipy.special import expit, logit, ndtri
from scipy.optimize import minimize
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import roc_auc_score, average_precision_score
from threadpoolctl import threadpool_limits

threadpool_limits(2)

# =====================================================================
# 0. SETTINGS
# =====================================================================

FINAL_SEED = 20261124
BASE_FOLDS = 4
BASE_REPEATS = 2
CAL_FOLDS = 4
THRESHOLD_BOOTSTRAPS = 64

# Print every original single-model triplet and fusion method.
PRINT_ALL_FIXED = True

# All pooled configurations are saved to CSV regardless.
PRINT_ALL_CONFIGURATIONS = False

# To resume an interrupted run, replace None with its output folder.
RESUME_DIR = RESEARCH_SETTINGS.get("resume_directory")

FINAL_START = time.monotonic()

# =====================================================================
# 1. RECOVER ORIGINAL DEFINITIONS IF NECESSARY
# =====================================================================

needed = [
    "D", "T", "FOLDS", "fold_df", "BASE_KEYS",
    "base_fit", "base_predict", "data_pack", "take",
    "fusion_fit", "fusion_predict",
    "raw_extract", "dev", "TRIALS",
    "QC13", "lock", "sha_file"
]

# Use the reviewed local source, not arbitrary notebook state or an archive search.
BASE_ADAPTATION_SHA256 = "6f52d15efb72b4e3d93789ea82118daf938e6d713a29eba85b4b02e1ed28d39d"
base_source = RESEARCH_BASE_SOURCE.read_bytes()
if hashlib.sha256(base_source).hexdigest() != BASE_ADAPTATION_SHA256:
    raise RuntimeError("Base training adaptation differs from the reviewed source.")
marker = "# ====== Main experiment ======"
base_prefix, separator, _ = base_source.decode("utf-8").partition(marker)
if not separator:
    raise RuntimeError("Base training experiment boundary is missing.")
exec(compile(base_prefix, str(RESEARCH_BASE_SOURCE), "exec"), globals())
recovered = True

assert all(k in globals() for k in needed)

if recovered or "PDEV" not in globals():
    PDEV = data_pack(D, dev, "DEVELOPMENT")

# =====================================================================
# 2. IMMUTABLE COHORT VERIFICATION
# =====================================================================

def final_roster_hash(frame):

    return hashlib.sha256(
        frame[["participant_id", "target"]]
        .to_csv(index=False)
        .encode()
    ).hexdigest()


assert len(D) == 310 and len(T) == 80

assert D.target.value_counts().to_dict() == {
    1: 266, 0: 44
}

assert T.target.value_counts().to_dict() == {
    1: 69, 0: 11
}

assert final_roster_hash(D) == (
    "7c02035e70b3a277a635940e0cfa9786"
    "bddfd70e9b68d031370c99d691fe6255"
)

assert final_roster_hash(T) == (
    "177ff5eed55de1f4ce4705d33e052f2"
    "a2fa8c3d79e17eb815c7e357ea34a9ba9"
)

assert not set(D.participant_id) & set(T.participant_id)
assert not set(D.participant_id) & (lock | QC13)

assert PDEV["frame"].participant_id.tolist() == (
    D.participant_id.tolist()
)

assert np.array_equal(
    PDEV["frame"].target.to_numpy(int),
    D.target.to_numpy(int)
)

assert len(FOLDS) == 6

FY = D.target.to_numpy(int)
FKEYS = list(BASE_KEYS)

assert set(FKEYS) == {
    "EEG_A", "EEG_B",
    "MRI_C", "MRI_D", "MRI_VBM",
    "BEH_D", "BEH_E", "BEH_F",
    "META_ONLY"
}

FIDX = {k: i for i, k in enumerate(FKEYS)}

FOLD_HASH = hashlib.sha256(
    fold_df.to_csv(index=False).encode()
).hexdigest()

assert FOLD_HASH == (
    "3a7effe25570cb2117a60178c5b0d371"
    "d279bc89a7301c18a53b1b8fd908bf12"
)

# =====================================================================
# 3. COMPLETE PREDECLARED SEARCH SPACE
# =====================================================================

EEG_MODELS = ["EEG_A", "EEG_B"]

MRI_MODELS = [
    "MRI_C", "MRI_D", "MRI_VBM"
]

BEH_MODELS = [
    "BEH_D", "BEH_E", "BEH_F"
]


def nonempty_subsets(items):

    return [
        tuple(c)
        for n in range(1, len(items) + 1)
        for c in itertools.combinations(items, n)
    ]


EEG_GROUPS = nonempty_subsets(EEG_MODELS)
MRI_GROUPS = nonempty_subsets(MRI_MODELS)
BEH_GROUPS = nonempty_subsets(BEH_MODELS)

FIXED_METHODS = [
    "MEAN",
    "LOGIT_MEAN",
    "RANK_MEAN",
    "ZMEAN",
    "CAL_MEAN",
    "CONVEX",
    "SHRINK",
    "PAIR_AUC",
    "PAIR_AUC_STRONG",
    "RIDGE",
    "RESIDUAL_MLP"
]

POOL_METHODS = [
    "MEAN",
    "RANK_MEAN",
    "CAL_MEAN",
    "SHRINK",
    "RIDGE"
]

POLICIES = [
    "YOUDEN",
    "BALANCED",
    "MAXMIN",
    "SHRUNK_BALANCED",
    "BOOT_STABLE"
]

RECIPES = {}


def register_recipe(
    groups,
    method,
    category,
    eligible
):

    groups = tuple(tuple(g) for g in groups)

    combo = "__".join(
        "+".join(g) for g in groups
    )

    name = method + "__" + combo

    assert name not in RECIPES

    RECIPES[name] = {
        "groups": groups,
        "method": method,
        "category": category,
        "eligible": eligible,
        "combo": combo
    }


# Every one of the 147 trimodal combinations.

for groups in itertools.product(
    EEG_GROUPS,
    MRI_GROUPS,
    BEH_GROUPS
):

    fixed = all(len(g) == 1 for g in groups)

    methods = (
        FIXED_METHODS if fixed else POOL_METHODS
    )

    for method in methods:

        register_recipe(
            groups,
            method,
            "FIXED" if fixed else "POOLED",
            True
        )

# Individual modality reference models.

for key in FKEYS:

    register_recipe(
        [(key,)],
        "MEAN",
        "UNIMODAL",
        False
    )

# Matched bimodal ablations.

for left, right in [
    (EEG_MODELS, MRI_MODELS),
    (EEG_MODELS, BEH_MODELS),
    (MRI_MODELS, BEH_MODELS)
]:

    for a, b in itertools.product(left, right):

        register_recipe(
            [(a,), (b,)],
            "MEAN",
            "BIMODAL",
            False
        )

# Metadata replacement controls.

for eeg, beh in itertools.product(
    EEG_MODELS, BEH_MODELS
):

    register_recipe(
        [(eeg,), ("META_ONLY",), (beh,)],
        "MEAN",
        "METADATA_CONTROL",
        False
    )

RNAMES = list(RECIPES)

RIDX = {
    name: i
    for i, name in enumerate(RNAMES)
}

FIXED_COMBOS = sorted({
    r["combo"]
    for r in RECIPES.values()
    if r["category"] == "FIXED"
})

assert len(FIXED_COMBOS) == 18

CONFIGS = [
    name + "@@" + policy
    for name in RNAMES
    for policy in POLICIES
]

CONFIG_RECIPE = np.repeat(
    np.arange(len(RNAMES)),
    len(POLICIES)
)

CONFIG_INDEX = {
    name: i
    for i, name in enumerate(CONFIGS)
}

PLAN = {
    "version": "FINAL_NESTED_ENSEMBLE_V1",
    "seed": FINAL_SEED,
    "base_folds": BASE_FOLDS,
    "base_repeats": BASE_REPEATS,
    "calibration_folds": CAL_FOLDS,
    "threshold_bootstraps": THRESHOLD_BOOTSTRAPS,
    "development_hash": final_roster_hash(D),
    "test_hash": final_roster_hash(T),
    "fold_hash": FOLD_HASH,
    "recipes": RECIPES,
    "threshold_policies": POLICIES,
    "selection_objective": {
        "AUC": 0.45,
        "BA": 0.25,
        "MIN_RECALL": 0.20,
        "MACRO_F1": 0.10
    },
    "test_status": (
        "Historical repeatedly examined; retrospective only"
    )
}

PLAN_TEXT = json.dumps(
    PLAN, sort_keys=True, indent=2
)

if RESUME_DIR is None:

    FINAL_OUT = RESEARCH_SETTINGS["output_root"] / (
        "HBN_FUSION_ULTIMATE_STRICT310_"
        + datetime.now(timezone.utc).strftime(
            "%Y%m%d_%H%M%S"
        )
    )

    FINAL_OUT.mkdir(
        mode=0o700, parents=False, exist_ok=False
    )

    (FINAL_OUT / "PLAN.json").write_text(
        PLAN_TEXT
    )

else:

    FINAL_OUT = Path(RESUME_DIR)

    assert FINAL_OUT.is_dir()

    assert (
        FINAL_OUT / "PLAN.json"
    ).read_text() == PLAN_TEXT, (
        "Resume settings differ from original run."
    )

D[["participant_id", "target"]].to_csv(
    FINAL_OUT / "DEVELOPMENT_ROSTER.csv",
    index=False
)

T[["participant_id", "target"]].to_csv(
    FINAL_OUT / "TEST_ROSTER.csv",
    index=False
)

fold_df.to_csv(
    FINAL_OUT / "FOLDS_USED.csv",
    index=False
)

print("=" * 100)
print("HBN FINAL ENSEMBLE FUSION")
print("Development:", len(D))
print("Retrospective test:", len(T))
print("Original combinations:", len(FIXED_COMBOS))
print("Trimodal subset combinations:", 147)
print("Fusion score recipes:", len(RECIPES))
print("Recipe + threshold configurations:", len(CONFIGS))
print("Base models per ensemble:", BASE_FOLDS * BASE_REPEATS)

print(
    "Planned base-fit calls:",
    (len(FOLDS) + 1)
    * (CAL_FOLDS + 1)
    * BASE_FOLDS
    * BASE_REPEATS
)

print("Output:", FINAL_OUT)
print("=" * 100)

# =====================================================================
# 4. HELPER FUNCTIONS
# =====================================================================

def clip_p(p):

    return np.clip(
        np.asarray(p, float),
        1e-5,
        1 - 1e-5
    )


def safe_logit(p):
    return logit(clip_p(p))


def group_matrix(p, groups):

    return np.column_stack([

        p[:, [FIDX[k] for k in group]].mean(axis=1)

        for group in groups
    ])


def balanced_weights(y):

    y = np.asarray(y, int)

    return np.where(
        y == 1,
        0.5 / np.sum(y == 1),
        0.5 / np.sum(y == 0)
    )


def atomic_npz(path, **arrays):

    temp = path.with_suffix(
        path.suffix + ".tmp"
    )

    with open(temp, "wb") as f:
        np.savez_compressed(f, **arrays)

    os.replace(temp, path)


def atomic_csv(frame, path):

    temp = path.with_suffix(
        path.suffix + ".tmp"
    )

    frame.to_csv(
        temp,
        index=False,
        compression=(
            "gzip" if str(path).endswith(".gz")
            else None
        )
    )

    os.replace(temp, path)


# =====================================================================
# 5. REGULARIZED MONOTONIC SIGMOID CALIBRATION
#
# Positive slope preserves the ordering of a single score.
# Calibration is not claimed to increase AUC by itself.
# =====================================================================

def fit_sigmoid(score, y, balanced=False):

    score = np.asarray(score, float)
    y = np.asarray(y, int)

    mu = float(score.mean())
    sd = max(float(score.std()), 1e-6)

    z = (score - mu) / sd

    w = (
        balanced_weights(y)
        if balanced
        else np.full(len(y), 1 / len(y))
    )

    prior = 0.5 if balanced else y.mean()

    reg = 0.005

    def objective(theta):

        a, b = theta
        f = a * z + b
        p = expit(f)

        loss = np.sum(
            w * (
                np.logaddexp(0, f) - y * f
            )
        ) + reg * a * a

        error = w * (p - y)

        grad = np.array([
            np.sum(error * z) + 2 * reg * a,
            error.sum()
        ])

        return loss, grad

    opt = minimize(
        objective,
        x0=np.array([
            0.5,
            safe_logit(prior)
        ]),
        jac=True,
        method="L-BFGS-B",
        bounds=[
            (1e-4, 20.0),
            (-20.0, 20.0)
        ]
    )

    if opt.success and np.isfinite(opt.x).all():
        a, b = opt.x
    else:
        a = 1e-4
        b = safe_logit(prior)

    return {
        "mean": mu,
        "sd": sd,
        "slope": float(a),
        "intercept": float(b)
    }


def apply_sigmoid(obj, score):

    z = (
        np.asarray(score, float)
        - obj["mean"]
    ) / obj["sd"]

    return expit(
        obj["slope"] * z
        + obj["intercept"]
    )


# =====================================================================
# 6. SMOOTH RANK NORMALIZATION
# =====================================================================

def fit_rank_reference(x):

    refs = []

    for j in range(x.shape[1]):

        values, counts = np.unique(
            x[:, j], return_counts=True
        )

        cumulative = np.cumsum(counts)

        quantiles = (
            cumulative - 0.5 * counts
        ) / len(x)

        refs.append((
            values,
            quantiles
        ))

    return refs


def rank_transform(refs, x):

    out = []

    for j, (v, q) in enumerate(refs):

        if len(v) == 1:
            out.append(
                np.zeros(len(x))
            )
            continue

        u = np.interp(
            x[:, j],
            v,
            q,
            left=0.005,
            right=0.995
        )

        out.append(
            ndtri(
                np.clip(u, 0.005, 0.995)
            )
        )

    return np.column_stack(out)


# =====================================================================
# 7. REGULARIZED WEIGHT OPTIMIZATION
# =====================================================================

def simplex_optimize(fun, dimension, minimum=0.05):

    prior = np.full(
        dimension,
        1 / dimension
    )

    if dimension == 1:
        return prior

    opt = minimize(
        fun,
        prior,
        jac=True,
        method="SLSQP",
        bounds=[
            (minimum, 1.0)
        ] * dimension,
        constraints=[{
            "type": "eq",
            "fun": lambda w: w.sum() - 1,
            "jac": lambda w: np.ones_like(w)
        }],
        options={
            "maxiter": 150,
            "ftol": 1e-9
        }
    )

    if (
        not opt.success
        or not np.isfinite(opt.x).all()
    ):
        return prior

    return opt.x / opt.x.sum()


def probability_weights(x, y, strength, minimum):

    dimension = x.shape[1]
    prior = np.full(dimension, 1 / dimension)
    sw = balanced_weights(y)

    x = clip_p(x)

    def objective(w):

        p = clip_p(x @ w)

        loss = -np.sum(
            sw * (
                y * np.log(p)
                + (1 - y) * np.log1p(-p)
            )
        )

        grad = x.T @ (
            sw * (p - y) / (p * (1 - p))
        )

        penalty = strength * np.sum(
            (w - prior) ** 2
        )

        return (
            loss + penalty,
            grad + 2 * strength * (w - prior)
        )

    return simplex_optimize(
        objective,
        dimension,
        minimum
    )


def pairwise_weights(z, y, strength):

    dimension = z.shape[1]
    prior = np.full(dimension, 1 / dimension)

    pos = z[y == 1]
    neg = z[y == 0]

    delta = (
        pos[:, None, :]
        - neg[None, :, :]
    ).reshape(-1, dimension)

    def objective(w):

        d = delta @ w

        loss = np.logaddexp(
            0.0, -d
        ).mean()

        grad = -(
            delta.T @ expit(-d)
        ) / len(delta)

        return (
            loss + strength * np.sum(
                (w - prior) ** 2
            ),
            grad + 2 * strength * (w - prior)
        )

    return simplex_optimize(
        objective,
        dimension,
        minimum=0.05
    )


# =====================================================================
# 8. ALL FUSION HEADS
# =====================================================================

def fusion_head_raw(obj, x):

    method = obj["method"]

    if method == "MEAN":
        return x.mean(axis=1)

    if method == "LOGIT_MEAN":
        return safe_logit(x).mean(axis=1)

    if method == "RANK_MEAN":
        return rank_transform(
            obj["rank_ref"], x
        ).mean(axis=1)

    if method == "CAL_MEAN":

        scores = [
            apply_sigmoid(
                obj["branch_cal"][j],
                safe_logit(x[:, j])
            )
            for j in range(x.shape[1])
        ]

        return np.column_stack(scores).mean(axis=1)

    if method in ["CONVEX", "SHRINK"]:
        return clip_p(x) @ obj["weights"]

    if method == "RESIDUAL_MLP":

        return fusion_predict(
            obj["legacy"], x
        )

    z = np.clip(
        obj["scaler"].transform(
            safe_logit(x)
        ),
        -6, 6
    )

    if method == "ZMEAN":
        return z.mean(axis=1)

    if method in ["PAIR_AUC", "PAIR_AUC_STRONG"]:
        return z @ obj["weights"]

    if method == "RIDGE":
        return obj["model"].decision_function(z)

    raise ValueError(method)


def fit_fusion_head(p, y, recipe):

    x = group_matrix(
        p, recipe["groups"]
    )

    method = recipe["method"]

    obj = {
        "method": method,
        "groups": recipe["groups"]
    }

    if method == "RANK_MEAN":

        obj["rank_ref"] = fit_rank_reference(x)

    elif method == "CAL_MEAN":

        obj["branch_cal"] = [

            fit_sigmoid(
                safe_logit(x[:, j]),
                y,
                balanced=True
            )

            for j in range(x.shape[1])
        ]

    elif method in ["CONVEX", "SHRINK"]:

        obj["weights"] = probability_weights(
            x,
            y,
            strength=(
                0.05 if method == "CONVEX"
                else 0.12
            ),
            minimum=(
                0.10 if method == "CONVEX"
                else 0.05
            )
        )

    elif method in [
        "ZMEAN",
        "PAIR_AUC",
        "PAIR_AUC_STRONG",
        "RIDGE"
    ]:

        scaler = StandardScaler().fit(
            safe_logit(x)
        )

        z = np.clip(
            scaler.transform(
                safe_logit(x)
            ),
            -6, 6
        )

        obj["scaler"] = scaler

        if method == "RIDGE":

            obj["model"] = LogisticRegression(
                C=0.1,
                class_weight="balanced",
                solver="liblinear",
                max_iter=3000,
                random_state=FINAL_SEED
            ).fit(z, y)

        elif method.startswith("PAIR_AUC"):

            obj["weights"] = pairwise_weights(
                z,
                y,
                strength=(
                    0.30
                    if method == "PAIR_AUC_STRONG"
                    else 0.08
                )
            )

    elif method == "RESIDUAL_MLP":

        obj["legacy"] = fusion_fit(
            "RESIDUAL_MLP", x, y
        )

    # Training-only normalization of the fused score.

    s = fusion_head_raw(obj, x)

    obj["mean"] = float(s.mean())
    obj["sd"] = max(float(s.std()), 1e-6)

    return obj


def predict_fusion_head(obj, p):

    x = group_matrix(p, obj["groups"])

    s = fusion_head_raw(obj, x)

    s = (
        s - obj["mean"]
    ) / obj["sd"]

    assert np.isfinite(s).all()

    return s


# =====================================================================
# 9. REPEATED BASE-MODEL ENSEMBLE
#
# Each participant receives one OOF prediction per repeat.
# The ensemble retains all eight fold-trained base-model sets.
#
# No full-cohort single-model refit is used.
# =====================================================================

def fit_raw_final(indices, seed, tag):

    indices = np.asarray(indices, int)

    assert len(np.unique(indices)) == len(indices)

    y = FY[indices]

    members = []

    oof_sum = np.zeros(
        (len(indices), len(FKEYS)),
        dtype=float
    )

    oof_count = np.zeros(
        len(indices),
        dtype=int
    )

    for rep in range(BASE_REPEATS):

        cv = StratifiedKFold(
            n_splits=BASE_FOLDS,
            shuffle=True,
            random_state=seed + 1000 * rep
        )

        for fold, (tr, va) in enumerate(
            cv.split(
                np.zeros(len(indices)), y
            ),
            1
        ):

            fit_ix = indices[tr]
            val_ix = indices[va]

            assert not set(fit_ix) & set(val_ix)

            s = seed + 1000 * rep + 10 * fold

            member_tag = (
                f"{tag}_R{rep + 1}_F{fold}"
            )

            print(
                " BASE FIT", member_tag,
                "| train", len(fit_ix),
                "| held-out", len(val_ix),
                "| elapsed",
                round(
                    (time.monotonic() - FINAL_START)
                    / 60, 2
                ),
                "min",
                flush=True
            )

            train_pack = take(PDEV, fit_ix)

            model = base_fit(
                train_pack,
                (s + 1, s + 2),
                (s + 3, s + 4),
                member_tag
            )

            del train_pack

            valid_pack = take(PDEV, val_ix)

            p = base_predict(
                model, valid_pack
            )

            del valid_pack

            assert p.shape == (
                len(val_ix), len(FKEYS)
            )

            assert np.isfinite(p).all()

            oof_sum[va] += p
            oof_count[va] += 1

            members.append(model)

            gc.collect()

    assert np.all(
        oof_count == BASE_REPEATS
    )

    assert len(members) == (
        BASE_REPEATS * BASE_FOLDS
    )

    oof = oof_sum / oof_count[:, None]

    print(
        " Fitting fusion heads:",
        len(RNAMES),
        "|", tag,
        flush=True
    )

    heads = {}

    for name, recipe in RECIPES.items():

        heads[name] = fit_fusion_head(
            oof, y, recipe
        )

    return {
        "members": members,
        "heads": heads,
        "training_ids":
            D.participant_id.iloc[indices].tolist(),
        "tag": tag
    }


def predict_raw_final(obj, pack):

    assert not (
        set(obj["training_ids"])
        & set(pack["frame"].participant_id)
    )

    preds = [

        base_predict(member, pack)

        for member in obj["members"]
    ]

    # Ensemble first, then combine modalities.
    p = np.mean(
        np.stack(preds, axis=0),
        axis=0
    )

    s = np.column_stack([

        predict_fusion_head(
            obj["heads"][name], p
        )

        for name in RNAMES
    ])

    assert s.shape == (
        len(pack["frame"]),
        len(RNAMES)
    )

    assert np.isfinite(s).all()

    return s, p


# =====================================================================
# 10. COMPLETE METRICS
# =====================================================================

def metrics_final(y, score, pred):

    y = np.asarray(y, int)
    score = np.asarray(score, float)
    pred = np.asarray(pred, bool)

    tp = int(np.sum((y == 1) & pred))
    tn = int(np.sum((y == 0) & ~pred))
    fp = int(np.sum((y == 0) & pred))
    fn = int(np.sum((y == 1) & ~pred))

    sens = tp / max(tp + fn, 1)
    spec = tn / max(tn + fp, 1)

    precision = tp / max(tp + fp, 1)
    npv = tn / max(tn + fn, 1)

    f1_pos = (
        2 * tp
        / max(2 * tp + fp + fn, 1)
    )

    f1_neg = (
        2 * tn
        / max(2 * tn + fp + fn, 1)
    )

    denominator = np.sqrt(
        float(
            (tp + fp)
            * (tp + fn)
            * (tn + fp)
            * (tn + fn)
        )
    )

    mcc = (
        (tp * tn - fp * fn) / denominator
        if denominator > 0
        else 0.0
    )

    return {
        "AUC": roc_auc_score(y, score),
        "PR_AUC": average_precision_score(y, score),
        "ACC": (tp + tn) / len(y),
        "BA": 0.5 * (sens + spec),
        "SENS": sens,
        "SPEC": spec,
        "MIN_SS": min(sens, spec),
        "SS_GAP": abs(sens - spec),
        "PRECISION": precision,
        "NPV": npv,
        "F1": f1_pos,
        "F1_NODX": f1_neg,
        "MACRO_F1": 0.5 * (f1_pos + f1_neg),
        "MCC": mcc,
        "TN": tn,
        "FP": fp,
        "FN": fn,
        "TP": tp
    }


def utility_final(m):

    return (
        0.45 * m["AUC"]
        + 0.25 * m["BA"]
        + 0.20 * m["MIN_SS"]
        + 0.10 * m["MACRO_F1"]
    )


# =====================================================================
# 11. STRATIFIED BOOTSTRAP COUNTS FOR THRESHOLD STABILITY
# =====================================================================

def bootstrap_counts(y, seed):

    rng = np.random.default_rng(seed)

    out = np.zeros(
        (THRESHOLD_BOOTSTRAPS, len(y)),
        dtype=np.int32
    )

    for label in [0, 1]:

        ix = np.flatnonzero(y == label)

        out[:, ix] = rng.multinomial(
            len(ix),
            np.full(len(ix), 1 / len(ix)),
            size=THRESHOLD_BOOTSTRAPS
        )

    return out


# =====================================================================
# 12. FIVE THRESHOLD POLICIES
#
# Every threshold is selected from held-out development predictions.
# No test labels are used.
# =====================================================================

def fit_thresholds_final(y, s, boot):

    s = np.asarray(s, float)
    y = np.asarray(y, int)

    u = np.unique(s)

    anchor = 0.5 * (
        np.median(s[y == 1])
        + np.median(s[y == 0])
    )

    if len(u) == 1:

        return {
            k: float(u[0])
            for k in POLICIES
        }

    cuts = np.unique(np.r_[

        np.nextafter(u[0], -np.inf),

        0.5 * (u[:-1] + u[1:]),

        np.nextafter(u[-1], np.inf),

        anchor
    ])

    pred = s[:, None] >= cuts[None, :]

    sens = pred[y == 1].mean(axis=0)

    spec = (
        ~pred[y == 0]
    ).mean(axis=0)

    ba = 0.5 * (sens + spec)
    gap = np.abs(sens - spec)
    minimum = np.minimum(sens, spec)

    def select_cut(objective):

        best = np.max(objective)

        candidates = np.flatnonzero(
            objective >= best - 1e-10
        )

        i = candidates[
            np.argmin(
                np.abs(
                    cuts[candidates] - anchor
                )
            )
        ]

        return float(cuts[i])

    result = {}

    result["YOUDEN"] = select_cut(ba)

    result["BALANCED"] = select_cut(
        ba - 0.30 * gap
    )

    result["MAXMIN"] = select_cut(
        minimum + 0.10 * ba
    )

    result["SHRUNK_BALANCED"] = float(
        0.80 * result["BALANCED"]
        + 0.20 * anchor
    )

    # Bootstrap threshold stability.
    #
    # Evaluate how consistently each cutoff performs
    # across stratified resamples of calibration people.

    order = np.argsort(
        s, kind="stable"
    )

    ys = y[order]
    ss = s[order]

    bp = boot[:, order] * (
        ys[None, :] == 1
    )

    bn = boot[:, order] * (
        ys[None, :] == 0
    )

    cp = np.column_stack([
        np.zeros(len(boot)),
        np.cumsum(bp, axis=1)
    ])

    cn = np.column_stack([
        np.zeros(len(boot)),
        np.cumsum(bn, axis=1)
    ])

    positions = np.searchsorted(
        ss, cuts, side="left"
    )

    boot_sens = (
        1 - cp[:, positions] / np.sum(y == 1)
    )

    boot_spec = (
        cn[:, positions] / np.sum(y == 0)
    )

    boot_ba = 0.5 * (
        boot_sens + boot_spec
    )

    boot_min = np.minimum(
        boot_sens, boot_spec
    )

    boot_utility = (
        boot_min
        + 0.15 * boot_ba
    )

    stable_utility = (
        boot_utility.mean(axis=0)
        - 0.35 * boot_utility.std(axis=0)
    )

    result["BOOT_STABLE"] = select_cut(
        stable_utility
    )

    return result


# =====================================================================
# 13. STRICT ENSEMBLE-LEVEL CALIBRATION
#
# For every calibration fold:
#   1. Exclude its participants completely.
#   2. Train an entire repeated base-model ensemble.
#   3. Fit fusion heads on inner OOF base predictions.
#   4. Predict the excluded calibration participants.
#
# Thus the calibrator sees predictions produced by the
# complete ensemble pipeline, not in-sample fitted scores.
# =====================================================================

def crossfit_ensemble_scores(indices, seed, stage):

    indices = np.asarray(indices, int)
    y = FY[indices]

    stage.mkdir(
        parents=True,
        exist_ok=True
    )

    scores = np.full(
        (len(indices), len(RNAMES)),
        np.nan
    )

    base_scores = np.full(
        (len(indices), len(FKEYS)),
        np.nan
    )

    cv = StratifiedKFold(
        n_splits=CAL_FOLDS,
        shuffle=True,
        random_state=seed
    )

    for j, (tr, va) in enumerate(
        cv.split(
            np.zeros(len(indices)), y
        ),
        1
    ):

        file = stage / (
            f"CALIBRATION_FOLD_{j}.npz"
        )

        fit_ix = indices[tr]
        val_ix = indices[va]

        if file.exists():

            with np.load(
                file, allow_pickle=False
            ) as saved:

                assert np.array_equal(
                    saved["train_indices"],
                    fit_ix
                )

                assert np.array_equal(
                    saved["valid_indices"],
                    val_ix
                )

                scores[va] = saved["scores"]
                base_scores[va] = saved["base_scores"]

            print(
                "RESUMED",
                stage.name,
                "calibration fold",
                j,
                flush=True
            )

            continue

        print(
            "\nCALIBRATION",
            stage.name,
            f"{j}/{CAL_FOLDS}",
            "| training", len(fit_ix),
            "| calibration", len(val_ix),
            flush=True
        )

        model = fit_raw_final(
            fit_ix,
            seed + 10000 * j,
            f"{stage.name}_CAL{j}"
        )

        pack = take(
            PDEV, val_ix
        )

        q, p = predict_raw_final(
            model, pack
        )

        scores[va] = q
        base_scores[va] = p

        atomic_npz(
            file,
            train_indices=fit_ix,
            valid_indices=val_ix,
            scores=q,
            base_scores=p
        )

        del model, pack

        gc.collect()

    assert np.isfinite(scores).all()
    assert np.isfinite(base_scores).all()

    pd.DataFrame(
        base_scores,
        columns=FKEYS
    ).assign(
        participant_id=
            D.participant_id.iloc[indices].to_numpy(),
        target=y
    ).to_csv(
        stage / "CALIBRATION_BASE_OOF.csv",
        index=False
    )

    return scores


# =====================================================================
# 14. FIT CALIBRATORS, THRESHOLDS AND NESTED SELECTION
# =====================================================================

def fit_calibration_final(raw, y, seed):

    boot = bootstrap_counts(
        y, seed
    )

    calibrators = {}
    raw_thresholds = []
    probability_thresholds = []
    rows = []

    for j, name in enumerate(RNAMES):

        s = raw[:, j]
        recipe = RECIPES[name]

        # Natural cohort prevalence, not balanced weights,
        # is used for the final probability calibration.

        cal = fit_sigmoid(
            s,
            y,
            balanced=False
        )

        calibrators[name] = cal

        p = apply_sigmoid(cal, s)

        th = fit_thresholds_final(
            y, s, boot
        )

        for policy in POLICIES:

            cut = th[policy]

            pcut = float(
                apply_sigmoid(cal, cut)
            )

            config = name + "@@" + policy

            m = metrics_final(
                y, s, s >= cut
            )

            raw_thresholds.append(cut)
            probability_thresholds.append(pcut)

            rows.append({
                "config_id": config,
                "recipe": name,
                "method": recipe["method"],
                "combo": recipe["combo"],
                "category": recipe["category"],
                "eligible": recipe["eligible"],
                "policy": policy,
                "raw_threshold": cut,
                "probability_threshold": pcut,
                "utility": utility_final(m),
                **m
            })

    table = pd.DataFrame(rows)

    assert table.config_id.tolist() == CONFIGS

    eligible = table.loc[
        table.eligible
    ].copy()

    ranked = eligible.sort_values(
        ["utility", "AUC", "MIN_SS", "config_id"],
        ascending=[False, False, False, True]
    )

    choices = {
        "NESTED_BALANCED":
            ranked.config_id.iloc[0],

        "NESTED_AUC":
            eligible.sort_values(
                ["AUC", "utility", "MIN_SS", "config_id"],
                ascending=[
                    False, False, False, True
                ]
            ).config_id.iloc[0]
    }

    # Select the best method and threshold independently
    # for every one of the 18 original triplets.

    for combo in FIXED_COMBOS:

        g = ranked.loc[
            ranked.combo.eq(combo)
            & ranked.category.eq("FIXED")
        ]

        assert len(g) > 0

        choices[
            "NESTED_TRIPLET__" + combo
        ] = g.config_id.iloc[0]

    return {
        "calibrators": calibrators,
        "raw_thresholds":
            np.asarray(raw_thresholds, float),
        "probability_thresholds":
            np.asarray(probability_thresholds, float),
        "choices": choices,
        "selection": table.sort_values(
            ["utility", "AUC", "MIN_SS"],
            ascending=False
        )
    }


# =====================================================================
# 15. COMPLETE TRAINING PROCEDURE
# =====================================================================

def fit_complete_final(indices, seed, stage):

    indices = np.asarray(indices, int)
    y = FY[indices]

    raw = crossfit_ensemble_scores(
        indices,
        seed,
        stage
    )

    calibration = fit_calibration_final(
        raw,
        y,
        seed + 900000
    )

    calibration["selection"].to_csv(
        stage / "DEVELOPMENT_SELECTION.csv",
        index=False
    )

    (stage / "SELECTED_CONFIGS.json").write_text(
        json.dumps(
            calibration["choices"],
            indent=2
        )
    )

    print(
        "\nSELECTED —",
        stage.name
    )

    print(
        "Balanced:",
        calibration["choices"]["NESTED_BALANCED"]
    )

    print(
        "AUC:",
        calibration["choices"]["NESTED_AUC"]
    )

    print(
        calibration["selection"].loc[
            calibration["selection"].eligible,
            [
                "config_id",
                "AUC", "BA", "SENS",
                "SPEC", "F1", "utility"
            ]
        ].head(10).round(4).to_string(
            index=False
        ),
        flush=True
    )

    # Train the deployable ensemble on the entire
    # current training subset, using the same procedure.

    print(
        "\nTRAINING COMPLETE ENSEMBLE:",
        stage.name,
        flush=True
    )

    ensemble = fit_raw_final(
        indices,
        seed + 800000,
        f"{stage.name}_FULL"
    )

    return {
        "ensemble": ensemble,
        "calibration": calibration
    }


# =====================================================================
# 16. PREDICT ALL FROZEN CONFIGURATIONS
# =====================================================================

def predict_complete_final(
    bundle,
    pack,
    repeat,
    outer_fold
):

    raw, base_p = predict_raw_final(
        bundle["ensemble"],
        pack
    )

    cal = bundle["calibration"]

    p = np.column_stack([

        apply_sigmoid(
            cal["calibrators"][name],
            raw[:, j]
        )

        for j, name in enumerate(RNAMES)
    ])

    q = p[:, CONFIG_RECIPE]

    raw_expanded = raw[:, CONFIG_RECIPE]

    probability_th = cal[
        "probability_thresholds"
    ]

    raw_th = cal["raw_thresholds"]

    margin = q - probability_th[None, :]

    # Avoid a floating-point tie changing a
    # negative decision into a positive decision.

    margin = np.where(
        (margin == 0)
        & (raw_expanded < raw_th[None, :]),
        -np.finfo(float).eps,
        margin
    )

    nested_names = list(
        cal["choices"]
    )

    nested_indices = [
        CONFIG_INDEX[
            cal["choices"][k]
        ]
        for k in nested_names
    ]

    q = np.column_stack([
        q, q[:, nested_indices]
    ])

    margin = np.column_stack([
        margin, margin[:, nested_indices]
    ])

    thresholds = np.r_[
        probability_th,
        probability_th[nested_indices]
    ]

    names = CONFIGS + nested_names

    frame = pack["frame"]
    n = len(frame)
    k = len(names)

    output = pd.DataFrame({

        "config_id":
            np.repeat(names, n),

        "participant_id":
            np.tile(
                frame.participant_id.to_numpy(),
                k
            ),

        "target":
            np.tile(
                frame.target.to_numpy(int),
                k
            ),

        "score":
            q.T.ravel(),

        "threshold":
            np.repeat(thresholds, n),

        "margin":
            margin.T.ravel(),

        "repeat": repeat,

        "outer_fold": outer_fold
    })

    assert not output.duplicated([
        "config_id", "participant_id"
    ]).any()

    base_output = pd.DataFrame(
        base_p,
        columns=FKEYS
    ).assign(
        participant_id=
            frame.participant_id.to_numpy(),
        target=
            frame.target.to_numpy(int),
        repeat=repeat,
        outer_fold=outer_fold
    )

    return output, base_output


# =====================================================================
# 17. SUMMARIZE PREDICTIONS
# =====================================================================

def summarize_final(predictions):

    rows = []

    for name, g in predictions.groupby(
        "config_id", sort=False
    ):

        y = g.target.to_numpy(int)
        p = g.score.to_numpy(float)

        pred = (
            g.margin.to_numpy(float) >= 0
        )

        m = metrics_final(
            y, p, pred
        )

        m["BRIER"] = float(
            np.mean((p - y) ** 2)
        )

        if "@@" in name:

            recipe, policy = name.rsplit(
                "@@", 1
            )

            obj = RECIPES[recipe]

            category = obj["category"]
            combo = obj["combo"]
            method = obj["method"]
            eligible = obj["eligible"]

        else:

            category = "NESTED"
            combo = name
            method = "NESTED_SELECTION"
            policy = "NESTED_SELECTION"
            eligible = True

        rows.append({
            "config_id": name,
            "category": category,
            "combo": combo,
            "method": method,
            "policy": policy,
            "eligible": eligible,
            "utility": utility_final(m),
            **m
        })

    return pd.DataFrame(rows).sort_values(
        ["utility", "AUC", "MIN_SS"],
        ascending=False
    ).reset_index(drop=True)


# =====================================================================
# 18. ORIGINAL SIX OUTER VALIDATION FOLDS
#
# All selection and calibration are contained inside
# each outer-training subset.
# =====================================================================

outer_outputs = []
outer_bases = []
outer_ledger = []

for fi, (rep, fold, tr, va) in enumerate(
    FOLDS, 1
):

    tr = np.asarray(tr, int)
    va = np.asarray(va, int)

    assert not set(tr) & set(va)

    assert set(tr) | set(va) == set(
        range(len(D))
    )

    stage = FINAL_OUT / (
        f"OUTER_{fi:02d}"
    )

    stage.mkdir(
        parents=True,
        exist_ok=True
    )

    pred_path = stage / (
        "OUTER_PREDICTIONS.csv.gz"
    )

    base_path = stage / (
        "OUTER_BASE_SCORES.csv"
    )

    done_path = stage / "COMPLETE.json"

    print("\n" + "=" * 100)
    print("OUTER FOLD", fi, "/", len(FOLDS))
    print("Train:", len(tr), "| Validation:", len(va))
    print("=" * 100, flush=True)

    if (
        done_path.exists()
        and pred_path.exists()
        and base_path.exists()
    ):

        done = json.loads(
            done_path.read_text()
        )

        assert done["training_ids"] == (
            D.participant_id.iloc[tr].tolist()
        )

        assert done["validation_ids"] == (
            D.participant_id.iloc[va].tolist()
        )

        predictions = pd.read_csv(
            pred_path
        )

        base_scores = pd.read_csv(
            base_path
        )

        assert set(predictions.participant_id) == (
            set(D.participant_id.iloc[va])
        )

        outer_outputs.append(predictions)
        outer_bases.append(base_scores)
        outer_ledger.append(done)

        print(
            "Resumed completed outer fold",
            fi,
            flush=True
        )

        continue

    bundle = fit_complete_final(
        tr,
        FINAL_SEED + fi * 2000000,
        stage
    )

    validation_pack = take(
        PDEV, va
    )

    predictions, base_scores = (
        predict_complete_final(
            bundle,
            validation_pack,
            rep,
            fold
        )
    )

    atomic_csv(
        predictions,
        pred_path
    )

    atomic_csv(
        base_scores,
        base_path
    )

    selection = bundle[
        "calibration"
    ]["choices"]

    done = {
        "repeat": int(rep),
        "outer_fold": int(fold),
        "training_ids":
            D.participant_id.iloc[tr].tolist(),
        "validation_ids":
            D.participant_id.iloc[va].tolist(),
        "choices": selection
    }

    done_path.write_text(
        json.dumps(done, indent=2)
    )

    outer_outputs.append(predictions)
    outer_bases.append(base_scores)
    outer_ledger.append(done)

    primary = predictions.loc[
        predictions.config_id.eq(
            "NESTED_BALANCED"
        )
    ]

    m = metrics_final(
        primary.target,
        primary.score,
        primary.margin >= 0
    )

    print("\nOUTER VALIDATION — PRIMARY")

    print(
        pd.DataFrame([m])
        .round(4)
        .to_string(index=False)
    )

    del bundle, validation_pack

    gc.collect()

    print(
        "OUTER COMPLETED:",
        fi,
        "| elapsed hours:",
        round(
            (time.monotonic() - FINAL_START)
            / 3600, 3
        ),
        flush=True
    )

(FINAL_OUT / "OUTER_LEDGER.json").write_text(
    json.dumps(
        outer_ledger,
        indent=2
    )
)

# =====================================================================
# 19. DEVELOPMENT OOF RESULTS
# =====================================================================

dev_raw = pd.concat(
    outer_outputs,
    ignore_index=True
)

dev_base_raw = pd.concat(
    outer_bases,
    ignore_index=True
)

assert not dev_raw.duplicated([
    "config_id",
    "participant_id",
    "repeat"
]).any()

assert dev_raw.groupby(
    "config_id"
).size().eq(620).all()

assert set(dev_raw.participant_id) == (
    set(D.participant_id)
)

assert not set(dev_raw.participant_id) & (
    lock | QC13
)

# Each participant has two independent outer-held-out scores.
# Average probabilities and decision margins.

dev_avg = dev_raw.groupby(
    [
        "config_id",
        "participant_id",
        "target"
    ],
    as_index=False
)[
    ["score", "threshold", "margin"]
].mean()

assert dev_avg.groupby(
    "config_id"
).size().eq(310).all()

atomic_csv(
    dev_raw,
    FINAL_OUT / "DEV_OUTER_PREDICTIONS.csv.gz"
)

atomic_csv(
    dev_avg,
    FINAL_OUT / "DEV_OOF_MEAN.csv.gz"
)

dev_base_raw.to_csv(
    FINAL_OUT / "DEV_BASE_SCORES.csv",
    index=False
)

DEV_METRICS_FINAL = summarize_final(
    dev_avg
)

DEV_METRICS_FINAL.to_csv(
    FINAL_OUT / "DEV_METRICS.csv",
    index=False
)

# Per-fold performance for measuring instability.

fold_metrics = []

for (rep, fold), g in dev_raw.groupby(
    ["repeat", "outer_fold"]
):

    fold_metrics.append(
        summarize_final(g).assign(
            repeat=rep,
            outer_fold=fold
        )
    )

DEV_FOLD_METRICS = pd.concat(
    fold_metrics,
    ignore_index=True
)

DEV_FOLD_METRICS.to_csv(
    FINAL_OUT / "DEV_FOLD_METRICS.csv",
    index=False
)

fold_stability = DEV_FOLD_METRICS.groupby(
    "config_id"
)[
    ["AUC", "BA", "SENS", "SPEC", "F1"]
].agg(["mean", "std"])

fold_stability.columns = [
    "_".join(c)
    for c in fold_stability.columns
]

fold_stability.reset_index().to_csv(
    FINAL_OUT / "DEV_FOLD_STABILITY.csv",
    index=False
)

metric_columns = [
    "AUC", "PR_AUC", "ACC",
    "BA", "SENS", "SPEC",
    "PRECISION", "NPV",
    "F1", "F1_NODX",
    "MACRO_F1", "MCC", "BRIER"
]

print("\n" + "=" * 100)
print("DEVELOPMENT — TOP TRIMODAL CONFIGURATIONS")
print("=" * 100)

print(
    DEV_METRICS_FINAL.loc[
        DEV_METRICS_FINAL.category.isin(
            ["FIXED", "POOLED"]
        ),
        ["config_id"] + metric_columns
    ].head(30).round(4).to_string(
        index=False
    )
)

print("\nDEVELOPMENT — NESTED TRIPLET RESULTS")

print(
    DEV_METRICS_FINAL.loc[
        DEV_METRICS_FINAL.config_id.str.startswith(
            "NESTED_TRIPLET__"
        ),
        ["config_id"] + metric_columns
    ].round(4).to_string(index=False)
)

# =====================================================================
# 20. FINAL DEVELOPMENT-ONLY SELECTION
#
# Repeat the complete calibration / ensemble procedure
# using all 310 development participants.
# =====================================================================

final_stage = FINAL_OUT / (
    "FINAL_DEVELOPMENT"
)

final_stage.mkdir(
    parents=True,
    exist_ok=True
)

frozen_model_path = (
    FINAL_OUT / "FINAL_ENSEMBLE.joblib"
)

frozen_manifest_path = (
    FINAL_OUT / "FROZEN_BEFORE_TEST.json"
)

if (
    frozen_model_path.exists()
    and frozen_manifest_path.exists()
):

    manifest = json.loads(
        frozen_manifest_path.read_text()
    )

    assert manifest["model_sha256"] == (
        sha_file(frozen_model_path)
    )

    assert manifest["development_hash"] == (
        final_roster_hash(D)
    )

    assert manifest["test_hash"] == (
        final_roster_hash(T)
    )

    final_bundle = joblib.load(
        frozen_model_path
    )

    print("Resumed frozen final ensemble.")

else:

    final_bundle = fit_complete_final(
        np.arange(len(D)),
        FINAL_SEED + 20000000,
        final_stage
    )

    final_bundle["calibration"][
        "selection"
    ].to_csv(
        FINAL_OUT / "FINAL_SELECTION.csv",
        index=False
    )

    temp_model = frozen_model_path.with_suffix(
        ".joblib.tmp"
    )

    joblib.dump(
        final_bundle,
        temp_model,
        compress=3
    )

    os.replace(
        temp_model,
        frozen_model_path
    )

    manifest = {

        "development_size": len(D),

        "retrospective_test_size": len(T),

        "development_hash":
            final_roster_hash(D),

        "test_hash":
            final_roster_hash(T),

        "fold_hash":
            FOLD_HASH,

        "training_ids":
            D.participant_id.tolist(),

        "choices":
            final_bundle["calibration"]["choices"],

        "configurations":
            CONFIGS,

        "raw_thresholds":
            final_bundle["calibration"][
                "raw_thresholds"
            ].tolist(),

        "probability_thresholds":
            final_bundle["calibration"][
                "probability_thresholds"
            ].tolist(),

        "model_sha256":
            sha_file(frozen_model_path),

        "test_status":
            "Historical reused cohort; descriptive only",

        "additional_exclusions": [],

        "ensemble_members":
            BASE_FOLDS * BASE_REPEATS
    }

    frozen_manifest_path.write_text(
        json.dumps(manifest, indent=2)
    )

print("\n" + "=" * 100)
print("FROZEN BEFORE TEST")
print("=" * 100)

print(
    "PRIMARY BALANCED MODEL:",
    manifest["choices"]["NESTED_BALANCED"]
)

print(
    "AUC-FOCUSED MODEL:",
    manifest["choices"]["NESTED_AUC"]
)

for k, v in manifest["choices"].items():

    if k.startswith("NESTED_TRIPLET__"):
        print(k, "->", v)

# =====================================================================
# 21. RETROSPECTIVE TEST
#
# Test features are not accessed by this experiment
# before all models, calibrators and thresholds are frozen.
# =====================================================================

assert frozen_manifest_path.exists()

if "PTEST" not in globals():

    test_behavior, test_qc, test_trials = (
        raw_extract(
            T,
            set(T.participant_id)
        )
    )

    TRIALS.update(test_trials)

    test_qc.to_csv(
        FINAL_OUT / "RETROSPECTIVE_TEST_QC.csv",
        index=False
    )

    PTEST = data_pack(
        T,
        test_behavior,
        "RETROSPECTIVE_TEST"
    )

assert PTEST["frame"].participant_id.tolist() == (
    T.participant_id.tolist()
)

assert np.array_equal(
    PTEST["frame"].target.to_numpy(int),
    T.target.to_numpy(int)
)

test_predictions, test_base = (
    predict_complete_final(
        final_bundle,
        PTEST,
        repeat=0,
        outer_fold=0
    )
)

assert test_predictions.groupby(
    "config_id"
).size().eq(80).all()

assert set(test_predictions.participant_id) == (
    set(T.participant_id)
)

atomic_csv(
    test_predictions,
    FINAL_OUT / "TEST_PREDICTIONS.csv.gz"
)

test_base.to_csv(
    FINAL_OUT / "TEST_BASE_SCORES.csv",
    index=False
)

TEST_METRICS_FINAL = summarize_final(
    test_predictions
)

TEST_METRICS_FINAL.to_csv(
    FINAL_OUT / "TEST_METRICS.csv",
    index=False
)

# =====================================================================
# 22. COMPLETE DEVELOPMENT + TEST COMPARISON
# =====================================================================

metadata_columns = [
    "config_id",
    "category",
    "combo",
    "method",
    "policy",
    "eligible"
]

comparison = DEV_METRICS_FINAL.merge(

    TEST_METRICS_FINAL.drop(
        columns=[
            k for k in metadata_columns
            if k != "config_id"
        ]
    ),

    on="config_id",

    suffixes=("_DEV", "_TEST"),

    validate="one_to_one"
)

comparison["AUC_GAP"] = np.abs(
    comparison.AUC_DEV
    - comparison.AUC_TEST
)

comparison["BA_GAP"] = np.abs(
    comparison.BA_DEV
    - comparison.BA_TEST
)

comparison["ACC_GAP"] = np.abs(
    comparison.ACC_DEV
    - comparison.ACC_TEST
)

comparison["BOTH_DEV_RECALLS_70"] = (
    (comparison.SENS_DEV >= 0.70)
    & (comparison.SPEC_DEV >= 0.70)
)

comparison["BOTH_TEST_RECALLS_70"] = (
    (comparison.SENS_TEST >= 0.70)
    & (comparison.SPEC_TEST >= 0.70)
)

comparison["BOTH_COHORTS_RECALLS_70"] = (
    comparison.BOTH_DEV_RECALLS_70
    & comparison.BOTH_TEST_RECALLS_70
)

comparison = comparison.sort_values(
    ["utility_DEV", "AUC_DEV", "MIN_SS_DEV"],
    ascending=False
).reset_index(drop=True)

comparison.insert(
    0,
    "development_rank",
    np.arange(1, len(comparison) + 1)
)

comparison.to_csv(
    FINAL_OUT / "DEV_TEST_COMPARISON.csv",
    index=False
)

trimodal = comparison.loc[
    comparison.category.isin(
        ["FIXED", "POOLED"]
    )
].copy()

trimodal.to_csv(
    FINAL_OUT / "ALL_TRIMODAL_RESULTS.csv",
    index=False
)

# Retrospective ranking for inspection only.

trimodal.sort_values(
    ["AUC_TEST", "BA_TEST"],
    ascending=False
).to_csv(
    FINAL_OUT / "RETROSPECTIVE_TEST_RANKING.csv",
    index=False
)

print_columns = [
    "config_id",
    "AUC_DEV", "AUC_TEST",
    "BA_DEV", "BA_TEST",
    "ACC_DEV", "ACC_TEST",
    "SENS_DEV", "SENS_TEST",
    "SPEC_DEV", "SPEC_TEST",
    "F1_DEV", "F1_TEST",
    "MACRO_F1_DEV", "MACRO_F1_TEST",
    "MCC_DEV", "MCC_TEST",
    "AUC_GAP"
]

# =====================================================================
# 23. ONE NESTED WINNER FOR EVERY ORIGINAL TRIPLET
# =====================================================================

triplet_results = comparison.loc[
    comparison.config_id.str.startswith(
        "NESTED_TRIPLET__"
    )
].copy()

triplet_results["final_recipe"] = (
    triplet_results.config_id.map(
        manifest["choices"]
    )
)

triplet_results.to_csv(
    FINAL_OUT / "ALL_18_NESTED_TRIPLETS.csv",
    index=False
)

print("\n" + "=" * 100)
print("ALL 18 ORIGINAL TRIPLET COMBINATIONS")
print("Each method selected using development only.")
print("=" * 100)

print(
    triplet_results.sort_values(
        "AUC_DEV",
        ascending=False
    )[
        print_columns + ["final_recipe"]
    ].round(4).to_string(index=False)
)

# =====================================================================
# 24. EVERY FIXED TRIPLET + EVERY FUSION METHOD
#
# Keep the highest development-utility threshold
# per fusion recipe for the printed table.
#
# All five threshold variants remain in the CSV.
# =====================================================================

fixed = comparison.loc[
    comparison.category.eq("FIXED")
].copy()

fixed["recipe"] = (
    fixed.config_id.str.rsplit(
        "@@", n=1
    ).str[0]
)

fixed_best_threshold = (

    fixed.sort_values(
        ["utility_DEV", "AUC_DEV", "MIN_SS_DEV"],
        ascending=False
    )

    .drop_duplicates("recipe")
)

fixed_best_threshold.to_csv(
    FINAL_OUT / "ALL_FIXED_RECIPES.csv",
    index=False
)

if PRINT_ALL_FIXED:

    for combo in FIXED_COMBOS:

        print("\n" + "-" * 100)
        print("COMBINATION:", combo)

        g = fixed_best_threshold.loc[
            fixed_best_threshold.combo.eq(combo)
        ]

        print(
            g.sort_values(
                ["utility_DEV", "AUC_DEV"],
                ascending=False
            )[print_columns]
            .round(4)
            .to_string(index=False)
        )

# =====================================================================
# 25. BEST CONFIGURATIONS AND TARGET COUNTS
# =====================================================================

best_threshold = trimodal.copy()

best_threshold["recipe"] = (
    best_threshold.config_id.str.rsplit(
        "@@", n=1
    ).str[0]
)

best_threshold = (

    best_threshold.sort_values(
        ["utility_DEV", "AUC_DEV"],
        ascending=False
    )

    .drop_duplicates("recipe")
)

best_threshold.to_csv(
    FINAL_OUT / "BEST_DEV_THRESHOLD_PER_RECIPE.csv",
    index=False
)

print("\n" + "=" * 100)
print("TOP 30 — DEVELOPMENT-RANKED TRIMODAL MODELS")
print("=" * 100)

print(
    best_threshold[
        print_columns
    ].head(30).round(4).to_string(
        index=False
    )
)

print("\nTOP 30 — RETROSPECTIVE TEST AUC")
print("Descriptive ranking, NOT final model selection.")

print(
    best_threshold.sort_values(
        ["AUC_TEST", "BA_TEST"],
        ascending=False
    )[
        print_columns
    ].head(30).round(4).to_string(
        index=False
    )
)

balanced_both = trimodal.loc[
    trimodal.BOTH_COHORTS_RECALLS_70
].copy()

balanced_both.to_csv(
    FINAL_OUT / "DESCRIPTIVE_BOTH_RECALLS_70.csv",
    index=False
)

print("\nCONFIGURATIONS MEETING TARGETS")

print(
    "Development AUC >= 0.80:",
    int((trimodal.AUC_DEV >= 0.80).sum())
)

print(
    "Test AUC >= 0.80:",
    int((trimodal.AUC_TEST >= 0.80).sum())
)

print(
    "Development both recalls >= 0.70:",
    int(trimodal.BOTH_DEV_RECALLS_70.sum())
)

print(
    "Test both recalls >= 0.70:",
    int(trimodal.BOTH_TEST_RECALLS_70.sum())
)

print(
    "Both cohorts both recalls >= 0.70:",
    len(balanced_both)
)

print(
    "Both cohort AUCs >= 0.80:",
    int((
        (trimodal.AUC_DEV >= 0.80)
        & (trimodal.AUC_TEST >= 0.80)
    ).sum())
)

print(
    "All desired main metrics >= 0.70 "
    "with both AUCs >= 0.80:",
    int((
        (trimodal.AUC_DEV >= 0.80)
        & (trimodal.AUC_TEST >= 0.80)
        & trimodal.BOTH_COHORTS_RECALLS_70
        & (trimodal.ACC_DEV >= 0.70)
        & (trimodal.ACC_TEST >= 0.70)
        & (trimodal.F1_DEV >= 0.70)
        & (trimodal.F1_TEST >= 0.70)
    ).sum())
)

if PRINT_ALL_CONFIGURATIONS:

    print(
        comparison[print_columns]
        .round(4)
        .to_string(index=False)
    )

# =====================================================================
# 26. PRIMARY AND AUC-FOCUSED MODEL RESULTS
# =====================================================================

primary_tables = []

for name in [
    "NESTED_BALANCED",
    "NESTED_AUC"
]:

    row = comparison.loc[
        comparison.config_id.eq(name)
    ].iloc[0]

    table = pd.DataFrame({
        "Metric": metric_columns,

        "Development": [
            row[m + "_DEV"]
            for m in metric_columns
        ],

        "Retrospective_Test": [
            row[m + "_TEST"]
            for m in metric_columns
        ]
    })

    table["procedure"] = name

    table["final_recipe"] = (
        manifest["choices"][name]
    )

    primary_tables.append(table)

    print("\n" + "=" * 100)
    print(name)
    print(
        "FINAL RECIPE:",
        manifest["choices"][name]
    )
    print("=" * 100)

    print(
        table[
            [
                "Metric",
                "Development",
                "Retrospective_Test"
            ]
        ].round(4).to_string(index=False)
    )

    print("\nDevelopment confusion matrix:")

    print(np.array([
        [
            row["TN_DEV"],
            row["FP_DEV"]
        ],
        [
            row["FN_DEV"],
            row["TP_DEV"]
        ]
    ], dtype=int))

    print("\nRetrospective test confusion matrix:")

    print(np.array([
        [
            row["TN_TEST"],
            row["FP_TEST"]
        ],
        [
            row["FN_TEST"],
            row["TP_TEST"]
        ]
    ], dtype=int))

pd.concat(
    primary_tables,
    ignore_index=True
).to_csv(
    FINAL_OUT / "PRIMARY_FINAL_METRICS.csv",
    index=False
)

# =====================================================================
# 27. STRATIFIED BOOTSTRAP CONFIDENCE INTERVALS
#
# Conditional on the generated predictions.
# These intervals do not include all model-selection
# or training uncertainty.
# =====================================================================

def confidence_intervals(frame, seed, n_boot=2000):

    rng = np.random.default_rng(seed)

    y = frame.target.to_numpy(int)
    p = frame.score.to_numpy(float)
    pred = frame.margin.to_numpy(float) >= 0

    positive = np.flatnonzero(y == 1)
    negative = np.flatnonzero(y == 0)

    keys = [
        "AUC", "BA", "ACC",
        "SENS", "SPEC",
        "F1", "MACRO_F1", "MCC"
    ]

    values = {
        k: [] for k in keys
    }

    for _ in range(n_boot):

        ix = np.r_[

            rng.choice(
                positive,
                len(positive),
                replace=True
            ),

            rng.choice(
                negative,
                len(negative),
                replace=True
            )
        ]

        m = metrics_final(
            y[ix],
            p[ix],
            pred[ix]
        )

        for k in keys:
            values[k].append(m[k])

    observed = metrics_final(
        y, p, pred
    )

    return pd.DataFrame([

        {
            "metric": k,
            "estimate": observed[k],
            "CI_2.5": np.quantile(
                values[k], 0.025
            ),
            "CI_97.5": np.quantile(
                values[k], 0.975
            )
        }

        for k in keys
    ])


ci_tables = []

for split, data in [

    ("DEVELOPMENT", dev_avg),

    ("RETROSPECTIVE_TEST", test_predictions)

]:

    for name in [

        "NESTED_BALANCED",

        "NESTED_AUC"

    ]:

        g = data.loc[
            data.config_id.eq(name)
        ]

        ci = confidence_intervals(
            g,
            FINAL_SEED,
            n_boot=2000
        )

        ci["split"] = split
        ci["config_id"] = name

        ci_tables.append(ci)

CI_FINAL = pd.concat(
    ci_tables,
    ignore_index=True
)

CI_FINAL.to_csv(
    FINAL_OUT / "CONFIDENCE_INTERVALS.csv",
    index=False
)

print("\nPRIMARY CONFIDENCE INTERVALS")

print(
    CI_FINAL.round(4)
    .to_string(index=False)
)

# =====================================================================
# 28. MATCHED MODALITY ABLATIONS
# =====================================================================

ablations = comparison.loc[
    comparison.category.isin([
        "UNIMODAL",
        "BIMODAL",
        "METADATA_CONTROL"
    ])
].copy()

ablations.to_csv(
    FINAL_OUT / "MATCHED_ABLATIONS.csv",
    index=False
)

# =====================================================================
# 29. SAVE SOURCE AND FINAL ZIP
# =====================================================================

(FINAL_OUT / "ULTIMATE_FUSION_SOURCE.py").write_bytes(RESEARCH_FUSION_SOURCE.read_bytes())

FINAL_ZIP = FINAL_OUT.with_suffix(".zip")

with zipfile.ZipFile(

    FINAL_ZIP,
    "w",
    compression=zipfile.ZIP_DEFLATED,
    compresslevel=5

) as z:

    for path in FINAL_OUT.rglob("*"):

        if path.is_file():

            z.write(
                path,
                path.relative_to(FINAL_OUT)
            )

print("\n" + "=" * 100)
print("FINAL HBN ENSEMBLE EXPERIMENT COMPLETE")
print("=" * 100)

print(
    "Total evaluated configurations:",
    len(comparison)
)

print(
    "Primary frozen recipe:",
    manifest["choices"]["NESTED_BALANCED"]
)

print(
    "AUC-focused frozen recipe:",
    manifest["choices"]["NESTED_AUC"]
)

print(
    "Total elapsed hours:",
    round(
        (time.monotonic() - FINAL_START)
        / 3600, 3
    )
)

print("OUTPUT FOLDER:", FINAL_OUT)
print("DOWNLOAD ZIP:", FINAL_ZIP)
print("=" * 100)