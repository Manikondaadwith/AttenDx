"""Private, single-worker Model 3 inference. Load only the pinned research handoff."""
import hashlib
import json
import sys
import warnings
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
from scipy.special import expit
from sklearn.exceptions import InconsistentVersionWarning

from . import fitted

ROOT = Path(__file__).resolve().parents[2] / "AttenDx_Model3_Integration_Handoff"
SHA = "bc642ddef9dc37de4f7c4d67103c5e906a4a8e46dc5a08b299a558bd578ce76c"
CONFIG = "SHRINK__EEG_A__MRI_VBM__BEH_E+BEH_F@@BALANCED"
RECIPE = CONFIG.split("@@")[0]
THRESHOLD = 0.8233600276082677
RAW_THRESHOLD = -0.5979124618052899


@lru_cache(maxsize=1)
def load_model():
    manifest = json.loads((ROOT / "artifacts/FROZEN_BEFORE_TEST.json").read_text())
    idx = manifest["configurations"].index(CONFIG)
    if (manifest["model_sha256"] != SHA or manifest["probability_thresholds"][idx] != THRESHOLD
            or manifest["raw_thresholds"][idx] != RAW_THRESHOLD):
        raise ValueError("Frozen manifest mismatch")
    with (ROOT / "artifacts/FINAL_ENSEMBLE.joblib").open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
            raise ValueError("Frozen artifact checksum mismatch")
        stream.seek(0)
        for name, cls in vars(fitted).items():
            if isinstance(cls, type) and cls.__module__ == fitted.__name__:
                setattr(sys.modules["__main__"], name, cls)
        with warnings.catch_warnings():
            warnings.simplefilter("error", InconsistentVersionWarning)
            bundle = joblib.load(stream)
    ensemble = bundle["ensemble"]
    if len(ensemble["members"]) != 8 or set(ensemble["training_ids"]) != set(manifest["training_ids"]):
        raise ValueError("Frozen ensemble mismatch")
    for member in ensemble["members"]:
        member["eeg_a"].net.eval()
    return bundle


def fusion(base):
    bundle = load_model()
    head = bundle["ensemble"]["heads"][RECIPE]
    cal = bundle["calibration"]["calibrators"][RECIPE]
    groups = []
    for group in head["groups"]:
        values = np.column_stack([base[key] for key in group])
        if not np.isfinite(values).all() or np.any((values < 0) | (values > 1)):
            raise ValueError("Invalid modality probability")
        groups.append(values.mean(axis=1))
    combined = np.clip(np.column_stack(groups), 1e-5, 1 - 1e-5) @ head["weights"]
    raw = (combined - head["mean"]) / head["sd"]
    z = (raw - cal["mean"]) / cal["sd"]
    score = expit(cal["slope"] * z + cal["intercept"])
    margin, decision = decisions(score, raw)
    return raw, score, margin, decision


def decisions(score, raw):
    margin = score - THRESHOLD
    margin = np.where((margin == 0) & (raw < RAW_THRESHOLD), -np.finfo(float).eps, margin)
    return margin, margin >= 0
