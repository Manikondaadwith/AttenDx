"""Isolated execution entry point for one immutable Model 3 job snapshot."""
import hashlib
import json
import os
import sys
import time
import threading
import traceback
from importlib.metadata import PackageNotFoundError, distribution, version
from pathlib import Path

EEG_VERSION = "HBN_EEG_PYTHON_V8_0_2026-11-17"
MRI_VERSION = "deepmriprep-0.3.0-s8mwp1"
ERRORS = {
    "validating": "Scientific inputs or runtime could not be verified. Check the configured environment and retry.",
    "preprocessing_eeg": "EEG preprocessing did not produce usable eyes-closed measurements. Review the recording or replace it and retry.",
    "preprocessing_mri": "MRI preprocessing did not produce a usable s8mwp1 map. Verify the runtime, scan and reference geometry.",
    "processing_behavior": "The approved behavioral measurements failed the frozen SAAT or NIH feature checks.",
    "feature_validation": "Preprocessed measurements do not match the frozen Model 3 contract.",
    "fusion": "Frozen-model inference failed. Ask the operator to check the scientific service.",
    "report_generation": "The scientific result could not be saved. Retry the analysis.",
}


class StageError(Exception):
    """Controlled, participant-safe error message."""


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, allow_nan=False))
    temporary.replace(path)


def verified_asset(root, asset):
    path = (root / asset["storage_path"]).resolve()
    if not path.is_relative_to(root):
        raise StageError("A recording bundle could not be located securely. Upload it again.")
    hashes = {}
    for file, expected in [(path, asset["sha256"]), *((path.parent / name, sha) for name, sha in asset["sidecars"].items())]:
        if file.resolve().parent != path.parent or not file.is_file():
            raise StageError("A recording or matching sidecar is missing. Upload the bundle again.")
        with file.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != expected:
                raise StageError("A recording bundle changed after validation. Upload it again.")
            hashes[file.name] = digest
    return path, hashes


def verify_runtime(device):
    for package, required in (("deepmriprep", "0.3.0"), ("scikit-learn", "1.6.1"), ("fooof", "1.1.1")):
        try:
            installed = version(package)
        except PackageNotFoundError:
            raise StageError(f"Scientific dependency {package} is missing from the configured environment.") from None
        if installed != required:
            raise StageError(f"Scientific dependency {package} must be version {required}.")
    import torch

    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    if device not in {"cpu", "cuda", "queue"}:
        raise StageError("Set ATTENDX_MRI_DEVICE to auto, cpu, cuda or queue.")
    if device == "cuda" and not torch.cuda.is_available():
        raise StageError("CUDA is unavailable to the scientific worker. Configure CUDA or explicitly select CPU mode.")
    from .mri_assets import verify_package_assets

    # Verify before importing DeepMRIPrep. Its default downloader uses upstream's
    # default branch for missing files.
    data_path = Path(distribution("deepmriprep").locate_file("deepmriprep/data"))
    try:
        verify_package_assets(data_path)
    except (OSError, ValueError):
        raise StageError("DeepMRIPrep 0.3.0 assets are missing or mismatched. Provision the pinned runtime assets first.") from None
    if device != "queue":
        from deepmriprep import run_preprocess
        if not callable(run_preprocess):
            raise StageError("The installed DeepMRIPrep has no preprocessing entry point.")
    return device


def run(snapshot, work, root, device, stage):
    started = time.monotonic()
    stage("validating")
    device = verify_runtime(device)
    from .branches import CONTRACT, eeg_vector, predict_preprocessed
    from .model import RAW_THRESHOLD, RECIPE, load_model
    from .eeg_v8 import VERSION, extract_set_features
    from .mri_vbm import metadata_vector, preprocess_t1
    import numpy as np
    from .report_visuals import attribution, behavior_summary, eeg_sensitivity, eeg_visuals, load_reference, mri_attribution
    from .mri_report import save_influence, tissue_artifact, volume_artifact
    from nibabel.filebasedimages import ImageFileError

    if VERSION != EEG_VERSION:
        raise RuntimeError("EEG preprocessing version mismatch")
    eeg_path, eeg_hashes = verified_asset(root, snapshot["assets"]["eeg"])
    mri_path, _ = verified_asset(root, snapshot["assets"]["mri"])
    bundle = load_model()
    stage("processing_behavior")
    from .branches import behavior_values
    behavior = snapshot["behavior"]
    proxy = behavior.get("score_provenance",{}).get("kind") == "browser_task_proxy_v1"
    # Validate the original source record against fitted representations before expensive I/O.
    if behavior.get("schema_version") != 1:
        raise StageError("The behavioral source record uses an unsupported schema.")
    if behavior["age"] != snapshot["age"]:
        raise StageError("Behavioral age differs from the authorized acquisition metadata.")
    members = bundle["ensemble"]["members"]
    for key, recipe in CONTRACT["behavior_recipes"].items():
        sizes = {behavior_values(behavior, member["beh"][recipe]).shape for member in members}
        if sizes != {(1, 7 if key == "BEH_E" else 5)}:
            raise RuntimeError("Behavioral feature dimensions differ from Model 3")
    stage("preprocessing_eeg")
    features, qc, epochs, psd = extract_set_features(eeg_path, snapshot["session_id"], verified_hashes=eeg_hashes)
    artifact = work / "visuals"
    artifact.mkdir()
    visual = {"version":1, "eeg":False, "mri":{}}
    try:
        eeg_display = eeg_visuals(psd, epochs["channel_names"].tolist(), qc)
        write_json(artifact/"eeg.json", eeg_display)
        visual["eeg"] = bool(eeg_display["conditions"])
    except (KeyError, ValueError, OSError):
        stage("preprocessing_eeg", {"visual_summary":"unavailable"})
    del epochs, psd
    if not qc["condition_summary"]["EC"]["condition_usable"]:
        raise StageError("EEG did not meet the original eyes-closed clean-duration and interval requirements.")
    eeg = eeg_vector(features)
    eeg_qc = {
        "preprocessing_seconds": qc["processing_seconds"],
        "features": eeg.size, "finite_features": int(np.isfinite(eeg).sum()),
        "regional_coverage": qc["coverage"],
        "eyes_closed_clean_seconds": float(qc["condition_summary"]["EC"]["clean_seconds"]),
        "eyes_closed_valid_intervals": int(qc["condition_summary"]["EC"]["valid_intervals"]),
        "eyes_open_usable": bool(qc["condition_summary"]["EO"]["condition_usable"]),
        "posterior_iaf_available": bool(np.isfinite(eeg[0, 33:35]).all()),
    }
    stage("preprocessing_mri", eeg_qc)
    if device == "queue":
        from .cloud_mri import dispatch_mri
        mri_runner = dispatch_mri
    else:
        mri_runner = preprocess_t1
    voxels, mri_qc, aligned, tissue_paths, composition = mri_runner(mri_path, work / "mri", device, include_tissue=True)
    unknown_site = proxy and snapshot["site_acquisition"] == "unknown_demo"
    metadata = metadata_vector(snapshot["age"], "M" if snapshot["sex_male"] else "F",
                               "HBNsiteCBIC|VNavNorm" if unknown_site else snapshot["site_acquisition"], mri_qc["tiv_cm3"])
    if unknown_site:
        metadata[3:5]=0.0  # unknown category, explicitly experimental; never claim a known site
    stage("feature_validation", {"mri_voxels": int(voxels.size), "metadata_features": int(metadata.size)})
    if eeg.shape != (1, 37) or voxels.shape != (224181,) or metadata.shape != (6,):
        raise RuntimeError("Scientific feature shape mismatch")
    stage("fusion")
    result = predict_preprocessed(features, voxels, metadata, behavior)
    stage("report_generation", {"ensemble_members": len(result["members"])})
    contributions = None
    try:
        reference = load_reference()
        contributions = attribution(result, reference) if reference else None
    except (KeyError, ValueError, OSError):
        stage("report_generation", {"group_attribution":"unavailable"})
    for mode, source in (("original",mri_path),("gray",aligned)):
        try:
            visual["mri"][mode] = volume_artifact(source, artifact, mode)
        except (KeyError, ValueError, OSError, ImageFileError):
            stage("report_generation", {mode:"unavailable"})
    if "gray" in visual["mri"]:
        try:
            save_influence(aligned, artifact, visual["mri"]["gray"], mri_attribution(voxels, metadata))
        except (KeyError, ValueError, OSError, ImageFileError):
            stage("report_generation", {"mri_influence": "unavailable"})
    if "original" in visual["mri"]:
        try:
            visual["mri"]["tissue"] = tissue_artifact(tissue_paths, artifact, visual["mri"]["original"])
        except (KeyError, ValueError, OSError, ImageFileError):
            stage("report_generation", {"mri_tissue_segmentation": "unavailable"})
    visual["mri_composition"] = composition
    sensitivity = None
    try:
        sensitivity = eeg_sensitivity(eeg,result["base"],result["score"])
    except (KeyError,ValueError):
        stage("report_generation", {"eeg_feature_sensitivity":"unavailable"})
    cognitive = behavior_summary(behavior)
    provenance = behavior.get("score_provenance",{"kind":"original_hbn_nih7"})
    if provenance["kind"]=="estimated_from_original_computed_scores":
        cognitive["provenance"] = "Original HBN tasks with experimental estimated score inputs"
    if proxy:
        cognitive["provenance"] = provenance["notice"]
        cognitive["time_unit"] = "browser ms"
        for task,key in (("focus","flanker"),("flexibility","card_sort")):
            m=provenance["metrics"][key]
            cognitive[task]={"metrics":[["Accuracy",f"{100*m['accuracy']:.1f}%"],["Browser composite (0–10)",f"{m['composite_0_10']:.2f}"],["Standardized feature proxy",f"{m['feature_proxy']:.2f}"]]}
        if unknown_site:
            cognitive["provenance"] += " MRI acquisition category unknown; both site indicators set to zero (outside the validated contract)."
    return {
        **result, "report_type": "amfn_model3", "experimental_demo": proxy, "inference_status": "completed", "simulated": False,
        "session_id": snapshot["session_id"], "participant_id": snapshot["participant_id"], "session_date": snapshot["session_date"],
        "model_version": "AMFN-Model-3-experimental-demo" if proxy else "AMFN-Model-3", "preprocessing_versions": {"eeg": EEG_VERSION, "mri": MRI_VERSION, "behavior": "browser-task-proxy-v1" if proxy else "original-HBN-source"},
        "modality_compatibility": {"eeg": "compatible", "mri": "compatible", "behavior": "experimental_proxy" if proxy else "compatible"},
        "raw_threshold": RAW_THRESHOLD, "fusion_weights": bundle["ensemble"]["heads"][RECIPE]["weights"].tolist(),
        "scientific_qc": {"eeg": eeg_qc, "mri": mri_qc},
        "visualizations": visual, "contributions": contributions, "eeg_sensitivity":sensitivity, "cognition": cognitive, "behavior_score_provenance":provenance,
        "behavior_source_id": snapshot["behavior_source_id"],
        "cognitive_pdf_reference": snapshot["cognitive_pdf_reference"],
        "elapsed_seconds": time.monotonic() - started,
        "limitations": ["Research use only. The score is a frozen-model output and does not establish a clinical diagnosis.",
                        "NoDX is the original dataset’s no-assigned-diagnosis class.",
                        "MRI numerical QC does not include visual registration review.",
                        "Behavioral score source: " + cognitive["provenance"] + "."],
    }


def main():
    work, root = (Path(p).resolve() for p in sys.argv[1:3])
    parent_pid = int(sys.argv[3])

    def watch_parent():
        while os.getppid() == parent_pid:
            time.sleep(1)
        os._exit(143)

    threading.Thread(target=watch_parent, daemon=True).start()
    phase = "validating"
    started = time.monotonic()
    timings = {}

    def stage(next_phase, evidence=None):
        nonlocal phase, started
        now = time.monotonic()
        if phase != next_phase:
            timings[phase] = now - started
        phase, started = next_phase, now
        with (work / "stages.jsonl").open("a") as stream:
            stream.write(json.dumps({"phase": phase, "timestamp": time.time(), "timings": timings, "evidence": evidence}) + "\n")

    try:
        snapshot = json.loads((work / "inputs.json").read_text())
        result = run(snapshot, work, root, os.environ.get("ATTENDX_MRI_DEVICE", "auto").lower(), stage)
        write_json(work / "result.json", {**result, "processing_seconds": timings})
    except Exception as exc:
        from .cloud_mri import MRIQueueError
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        safe_error = isinstance(exc, (StageError, MRIQueueError))
        write_json(work / "error.json", {"message": str(exc) if safe_error else ERRORS[phase],
                                         "technical": f"{type(exc).__name__} at {Path(frame.filename).name}:{frame.lineno} ({frame.name})" + (f": {exc}" if isinstance(exc, MRIQueueError) else "")})
        sys.exit(1)


if __name__ == "__main__":
    main()
