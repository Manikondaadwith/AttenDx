"""Recreate the original upstream EEG batch and local HBNPACK checkpoints."""

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from . import batch_storage as store
    from .local_batch_io import checked_output, read_exclusions, reject_symlink_members
else:
    import batch_storage as store
    from local_batch_io import checked_output, read_exclusions, reject_symlink_members


CHECKPOINT_FILES = (
    "README.md", "pipeline_config.json", "manifests/cohort_manifest_592.csv",
    "manifests/excluded_missing_required_fields_3.csv", "manifests/processing_manifest.csv",
    "logs/processing_log.csv", "manifests/raw_eeg_inventory_592.csv",
    "manifests/preprocessing_config.json", "manifests/hydrocel_128_region_map.csv",
    "manifests/environment.json",
)


def now():
    return datetime.now(timezone.utc).isoformat()


def load_cohort(cohort_path, excluded):
    cohort = pd.read_csv(cohort_path, low_memory=False, dtype={"participant_id": "string"})
    if not {"participant_id", "diagnosis"} <= set(cohort.columns):
        raise ValueError("cohort CSV requires participant_id and diagnosis")
    cohort["participant_id"] = cohort["participant_id"].astype(str).str.upper().str.strip()
    cohort["diagnosis"] = cohort["diagnosis"].astype(str).str.strip()
    if not cohort.participant_id.str.fullmatch(r"[A-Z0-9_-]{1,128}").all():
        raise ValueError("invalid manifest ID")
    if len(cohort) != store.EXPECTED_N or cohort.participant_id.nunique() != store.EXPECTED_N:
        raise ValueError("cohort must have the 592 original unique scheduled IDs")
    if cohort.diagnosis.value_counts().to_dict() != store.EXPECTED_DIAG:
        raise ValueError("cohort diagnosis totals differ from the original source")
    if set(cohort.participant_id) & set(excluded):
        raise ValueError("an original NIH-incomplete exclusion remains in the schedule")
    if "target" in cohort and not pd.to_numeric(cohort.target, errors="coerce").eq(
        cohort.diagnosis.map({"ADHD": 1, "NoDX": 0})
    ).all():
        raise ValueError("diagnosis/target mismatch")
    return cohort


def sidecar_path(set_path):
    # Same name used by the archived loader, which verifies channel names and units.
    stem = set_path.stem[:-4] if set_path.stem.endswith("_eeg") else set_path.stem
    return set_path.with_name(stem + "_channels.tsv")


def summarize_inventory(raw_root, cohort):
    file_map, format_counts = store.discover_recordings(raw_root, cohort)
    if format_counts != store.EXPECTED_FORMAT:
        raise ValueError("raw inventory differs from the original SET/MAT counts or has ambiguous recordings")
    for entry in file_map.values():
        original = entry["path"]
        if not original.is_file() or not original.resolve().is_relative_to(raw_root):
            raise ValueError("an archived recording is missing or resolves outside the authorized root")
        if entry["format"] == "SET":
            sidecar = sidecar_path(original)
            if not sidecar.is_file() or not sidecar.resolve().is_relative_to(raw_root):
                raise ValueError("an original SET channels sidecar is missing or outside the authorized root")
            # MNE validates internally linked binary data on load. Refuse companion
            # symlinks pointing to another source tree; original filename conventions
            # pair the optional companion with the recording stem.
            fdt = original.with_suffix(".fdt")
            if (fdt.exists() or fdt.is_symlink()) and (
                not fdt.is_file() or not fdt.resolve().is_relative_to(raw_root)
            ):
                raise ValueError("a SET companion resolves outside the authorized root")
    return file_map


def identity(cohort_path, exclusions_path, file_map, raw_root, original_config=None):
    inventory = [[key, entry["format"], entry["path"].relative_to(raw_root).as_posix()]
                 for key, entry in file_map.items()]
    return {
        "processing_version": store.VERSION,
        "cohort_sha256": store.sha256_file(cohort_path),
        "exclusions_sha256": store.sha256_file(exclusions_path),
        "ordered_inventory_sha256": hashlib.sha256(
            json.dumps(inventory, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
        "reference_config_sha256": store.sha256_file(original_config) if original_config else None,
    }


@contextlib.contextmanager
def stage_lock(stage):
    fd = os.open(stage, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def restore_release(source, stage, cohort, excluded):
    source = Path(source).resolve(strict=True)
    reject_symlink_members(source)
    required = {
        "README.md", "pipeline_config.json", "manifests/cohort_manifest_592.csv",
        "manifests/excluded_missing_required_fields_3.csv", "manifests/processing_manifest.csv",
        "logs/processing_log.csv",
    }
    if not all((source / item).is_file() for item in required):
        raise ValueError("checkpoint is missing original handoff files")
    if json.loads((source / "pipeline_config.json").read_text()).get("processing_version") != store.VERSION:
        raise ValueError("checkpoint preprocessing version mismatch")
    roster = pd.read_csv(source / "manifests/cohort_manifest_592.csv", dtype={"participant_id": "string"})
    cols = ["participant_id", "diagnosis"]
    if list(roster[cols].itertuples(index=False, name=None)) != list(cohort[cols].itertuples(index=False, name=None)):
        raise ValueError("checkpoint cohort order or diagnosis differs from the approved manifest")
    if read_exclusions(source / "manifests/excluded_missing_required_fields_3.csv") != excluded:
        raise ValueError("checkpoint exclusions differ from the approved manifest")
    for rel in CHECKPOINT_FILES:
        old = source / rel
        if old.is_file():
            shutil.copyfile(old, stage / rel)
    for pack in sorted((source / "chunks").glob("participants_*.hbnpack")):
        if pack.is_file():
            shutil.copyfile(pack, stage / "chunks" / pack.name)


def complete(storage, cohort_ids):
    status = store.load_table(storage.status_path)
    completed = set()
    if not status.empty:
        required = {"participant_id", "status", "processing_version"}
        if not required <= set(status.columns) or status.participant_id.duplicated().any():
            raise ValueError("invalid checkpoint status manifest")
        for row in status.itertuples(index=False):
            pid = str(row.participant_id)
            if (pid in cohort_ids and row.status in store.TERMINAL_STATUSES
                and row.processing_version == store.VERSION and pid in storage.pack_index
                and set(store.REQUIRED_OUTPUTS) <= storage.pack_index[pid]["files"]):
                completed.add(pid)
    if set(storage.pack_index) - completed:
        raise ValueError("checkpoint has a pack without its matching committed terminal status")
    return completed


def checkpoint(storage, pending, *, include_detail):
    if pending:
        sequence = len(list(storage.chunks.glob("participants_local_*.hbnpack"))) + 1
        target = storage.chunks / f"participants_local_{sequence:04d}.hbnpack"
        while target.exists():
            sequence += 1
            target = storage.chunks / f"participants_local_{sequence:04d}.hbnpack"
        storage._write_participant_pack(pending, target)
        storage.pack_index = storage.rebuild_pack_index()
    storage.refresh_reports(include_detail=include_detail)
    status = store.load_table(storage.status_path)
    if not status.empty:
        status = status[status.participant_id.astype(str).isin(set(storage.cohort.participant_id))
                        & status.processing_version.astype(str).eq(store.VERSION)]
    counts = status.status.astype(str).value_counts().to_dict() if not status.empty else {}
    store.atomic_json({
        "processing_version": store.VERSION,
        "cohort_total": store.EXPECTED_N,
        "terminal_processed": sum(counts.get(name, 0) for name in store.TERMINAL_STATUSES),
        "failed_retryable": counts.get("FAILED_RETRYABLE", 0),
        "currently_processing": counts.get("PROCESSING", 0),
        "published_pack_participant_count": len(storage.pack_index),
        "updated_at": now(),
        "latest_batch_participants": sorted(set(pending)),
        "cumulative_pack_files": [p.name for p in sorted(storage.chunks.glob("participants_*.hbnpack"))],
        "expanded_participant_folders_retained": True,
        "remote_published": False,
    }, storage.stage / "reports" / "checkpoint_summary.json")
    # No deletion/compaction here. Expanded participant outputs plus prior
    # immutable packs stay on the authorized local volume.


def initialize_stage(stage, lock, cohort, excluded, raw_map, source, original_config):
    identity_file = stage / "local_checkpoint_identity.json"
    reject_symlink_members(stage)
    if identity_file.exists():
        if json.loads(identity_file.read_text()) != lock:
            raise ValueError("this stage belongs to different approved inputs")
        if source:
            raise ValueError("initial checkpoint restore is only allowed for an empty stage")
        return
    if any(stage.iterdir()):
        raise ValueError("nonempty legacy output must be imported into a new stage")
    config = json.loads(original_config.read_text(encoding="utf-8"))
    if config.get("processing_version") != store.VERSION or config.get("explicit_exclusions") != excluded:
        raise ValueError("missing or mismatching approved original preprocessing configuration")
    for name in ("participants", "manifests", "reports", "logs", "chunks"):
        (stage / name).mkdir(mode=0o700)
    if source:
        restore_release(source, stage, cohort, excluded)
    store.atomic_json(config, stage / "pipeline_config.json")
    store.atomic_json(config, stage / "manifests" / "preprocessing_config.json")
    store.atomic_csv(cohort, stage / "manifests" / "cohort_manifest_592.csv")
    store.atomic_csv(pd.DataFrame([
        {"participant_id": pid, "reason": reason, "analysis_status": "EXCLUDED_NOT_IN_592_COHORT"}
        for pid, reason in excluded.items()
    ]), stage / "manifests" / "excluded_missing_required_fields_3.csv")
    store.atomic_csv(pd.DataFrame([
        {"participant_id": row.participant_id, "diagnosis": row.diagnosis,
         "format": raw_map[row.participant_id]["format"], "source_path": str(raw_map[row.participant_id]["path"])}
        for row in cohort.itertuples(index=False)
    ]), stage / "manifests" / "raw_eeg_inventory_592.csv")
    (stage / "README.md").write_text("Private local checkpoint. Do not share these participant outputs.\n")
    (stage / "chunks" / "README.md").write_text("Original HBNPACK participant artifacts.\n")
    store.atomic_json(lock, identity_file)


def run_batch(*, raw_root, cohort_path, exclusions_path, original_config, output,
              restore=None, inventory_only=False, worker=None):
    raw_root = Path(raw_root).resolve(strict=True)
    cohort_path = Path(cohort_path).resolve(strict=True)
    exclusions_path = Path(exclusions_path).resolve(strict=True)
    original_config = Path(original_config).resolve(strict=True)
    if restore:
        restore = Path(restore).resolve(strict=True)
    stage = checked_output(output, sources=(raw_root, cohort_path, exclusions_path, original_config)
                           + ((restore,) if restore else ()))
    excluded = read_exclusions(exclusions_path)
    cohort = load_cohort(cohort_path, excluded)
    raw_map = summarize_inventory(raw_root, cohort)
    if inventory_only:
        return {"scheduled": len(cohort), "mode": "inventory-only"}
    stage.mkdir(mode=0o700, exist_ok=True)
    signature = identity(cohort_path, exclusions_path, raw_map, raw_root, original_config)
    with stage_lock(stage):
        initialize_stage(stage, signature, cohort, excluded, raw_map, restore, original_config)
        storage = store.BatchStorage(stage, cohort, raw_map)
        eligible = set(cohort.participant_id)
        completed = complete(storage, eligible)
        todo = cohort[~cohort.participant_id.isin(completed)]
        if not todo.empty and worker is None:
            if __package__:
                from . import preprocess_resting_state as science
            else:
                import preprocess_resting_state as science
            if not science.HAVE_FOOOF:
                raise RuntimeError("original FOOOF features require the approved environment")
            worker = science.process_participant
            import platform
            from importlib import metadata
            names = ("numpy", "pandas", "scipy", "mne", "pyprep", "mne-icalabel", "python-picard", "fooof")
            env = {"python": platform.python_version(), "fooof_available": True}
            for name in names:
                env[name] = metadata.version(name)
            store.atomic_json(env, stage / "manifests" / "environment.json")
            store.atomic_csv(pd.DataFrame([
                {"channel": ch, "region": science.REGION[ch], "x_m": science.POSITIONS[ch][0],
                 "y_m": science.POSITIONS[ch][1], "z_m": science.POSITIONS[ch][2]}
                for ch in science.SCALP_CHANNELS
            ]), stage / "manifests" / "hydrocel_128_region_map.csv")
        pending = []
        positions = {str(pid): i for i, pid in enumerate(cohort.participant_id, 1)}
        attempted = failures = 0
        for row in todo.itertuples(index=False):
            pid = str(row.participant_id)
            started = now()
            common = {
                "participant_id": pid, "diagnosis": str(row.diagnosis), "format": raw_map[pid]["format"],
                "processing_version": store.VERSION, "source_path": str(raw_map[pid]["path"]),
                "processing_started_at": started, "run_position": positions[pid],
            }
            storage.save_status({**common, "status": "PROCESSING", "processing_finished_at": "", "error": ""})
            try:
                values, _ = worker(row, file_map=raw_map, stage=stage)
                if values.get("status") not in store.TERMINAL_STATUSES:
                    raise ValueError("worker returned unknown status")
            except Exception as exc:
                failures += 1
                storage.save_status({
                    **common, "status": "FAILED_RETRYABLE", "processing_finished_at": now(),
                    "error": f"{type(exc).__name__}: {exc}", "elapsed_seconds": np.nan,
                })
            else:
                storage.save_status({**common, **values, "processing_finished_at": now()})
                pending.append(pid)
            attempted += 1
            if attempted % store.CHECKPOINT_N == 0:
                checkpoint(storage, pending, include_detail=attempted == len(todo))
                pending.clear()
        if not attempted or attempted % store.CHECKPOINT_N:
            checkpoint(storage, pending, include_detail=True)
        return {"scheduled": len(cohort), "attempted": attempted, "failed_retryable": failures,
                "packed_terminal": len(storage.pack_index)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--cohort", type=Path, required=True, dest="cohort_path")
    parser.add_argument("--exclusions", type=Path, required=True, dest="exclusions_path")
    parser.add_argument("--original-config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--restore", type=Path)
    parser.add_argument("--inventory-only", action="store_true")
    try:
        print(json.dumps(run_batch(**vars(parser.parse_args(argv))), sort_keys=True))
    except Exception as exc:
        parser.exit(1, f"EEG batch stopped ({type(exc).__name__}); inspect the authorized private stage.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
