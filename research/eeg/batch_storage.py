"""Original local EEG collection/checkpoint helpers, ported from notebook cell 0."""

import hashlib
import io
import os
import json
import re
import time
import zipfile
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

VERSION = "HBN_EEG_PYTHON_V8_0_2026-11-17"
EXPECTED_N = 592
EXPECTED_DIAG = {"ADHD": 380, "NoDX": 212}
EXPECTED_FORMAT = {"SET": 521, "MAT": 71}
CHECKPOINT_N = 40
PACK_MAGIC = b"HBNPACK1\0"
TERMINAL_STATUSES = {
    "PROCESSED", "PROCESSED_WITH_QC_GAPS", "PROCESSED_NO_VALID_INTERVALS",
    "PROCESSED_EXPLORATORY_MAT"
}
REQUIRED_OUTPUTS = [
    "epochs.npz", "psd.npz", "features.json", "qc.json", "events.csv",
    "interval_qc.csv", "segment_qc.csv", "channel_qc.csv", "ica_components.csv"
]

def discover_recordings(DATASET_ROOT, cohort):
    """Original combined SET/MAT filename discovery, requiring exactly one file per cohort row."""
    set_map, mat_map = defaultdict(list), defaultdict(list)
    for root_name in ["participants", "participants_additions"]:
        base = DATASET_ROOT / root_name
        if not base.exists():
            continue
        for p in base.rglob("*_task-RestingState_eeg.set"):
            m = re.search(r"sub-(NDAR[A-Z0-9]+)", str(p), re.I)
            if m:
                set_map[m.group(1).upper()].append(p)
        for p in base.rglob("RestingState.mat"):
            m = re.search(r"sub-(NDAR[A-Z0-9]+)", str(p), re.I)
            if m:
                mat_map[m.group(1).upper()].append(p)

    file_map, format_counts = {}, defaultdict(int)
    for pid in cohort.participant_id:
        ss = sorted(set(set_map.get(pid, [])))
        mm = sorted(set(mat_map.get(pid, [])))
        if len(ss) + len(mm) != 1:
            file_map[pid] = {"format": "MISSING_OR_AMBIGUOUS", "path": None,
                             "error": f"SET files={len(ss)}; MAT files={len(mm)}"}
        elif ss:
            file_map[pid] = {"format": "SET", "path": ss[0], "error": ""}
            format_counts["SET"] += 1
        else:
            file_map[pid] = {"format": "MAT", "path": mm[0], "error": ""}
            format_counts["MAT"] += 1
    return file_map, dict(format_counts)


@contextmanager
def _open_hbnpack_zip(pack_path):
    """Open an HBNPACK as ZIP in place without copying its payload to temp disk.

    HBNPACK is a ZIP archive preceded by PACK_MAGIC. Python's zipfile reader
    supports prepended data, so seeking past the short header is sufficient.
    Only members actually requested are read; the multi-gigabyte pack is not
    duplicated into a temporary ZIP file.
    """
    pack_path = Path(pack_path)
    raw = open(pack_path, "rb")
    zf = None
    try:
        magic = raw.read(len(PACK_MAGIC))
        if magic != PACK_MAGIC:
            raise ValueError(f"Invalid participant pack header: {pack_path.name}")
        raw.seek(len(PACK_MAGIC))
        zf = zipfile.ZipFile(raw, "r")
        yield zf
    finally:
        if zf is not None:
            zf.close()
        raw.close()


def participant_ids_from_pack(pack_path):
    with _open_hbnpack_zip(pack_path) as zf:
        payload = json.loads(zf.read("__meta__/manifest.json").decode("utf-8"))
        return [str(x) for x in payload.get("participant_ids", [])]


def read_pack_manifest(pack_path):
    with _open_hbnpack_zip(pack_path) as zf:
        return json.loads(zf.read("__meta__/manifest.json").decode("utf-8"))


def atomic_csv(df, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)

def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, np.ndarray):
        return json_safe(value.tolist())
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if value is pd.NA:
        return None
    return value

def atomic_json(obj, path):
    if not isinstance(path, (str, os.PathLike)):
        raise TypeError(
            "atomic_json expects arguments as (json_object, output_path); "
            f"received output_path={type(path).__name__}"
        )
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(json_safe(obj), indent=2, allow_nan=False, default=str))
    os.replace(tmp, path)

def load_table(path):
    return pd.read_csv(path) if path.exists() and path.stat().st_size else pd.DataFrame()

def upsert_row(path, row, key="participant_id"):
    df = load_table(path)
    safe_row = json_safe(row)
    if df.empty:
        df = pd.DataFrame([safe_row])
    else:
        if key in df.columns:
            df = df[df[key].astype(str) != str(safe_row[key])].reset_index(drop=True)
        for col in safe_row:
            if col not in df.columns:
                df[col] = np.nan
        row_values = {col: safe_row.get(col, np.nan) for col in df.columns}
        df = pd.DataFrame.from_records(df.to_dict(orient="records") + [row_values], columns=df.columns)
    atomic_csv(df, path)
    return df

def sha256_file(path, chunk_size=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

class BatchStorage:
    """Bind the archived checkpoint/report logic to an explicitly approved private stage."""

    def __init__(self, stage, cohort, file_map):
        self.stage = stage
        self.chunks = stage / "chunks"
        self.status_path = stage / "manifests" / "processing_manifest.csv"
        self.log_path = stage / "logs" / "processing_log.csv"
        self.feature_path = stage / "reports" / "participant_features.csv"
        self.cohort = cohort
        self.file_map = file_map
        self.pack_index = self.rebuild_pack_index()

    def rebuild_pack_index(self):
        """Index participant outputs without unpacking them onto Kaggle working disk."""
        index = {}
        for pack_path in sorted(self.chunks.glob("participants_*.hbnpack")):
            payload = read_pack_manifest(pack_path)
            if payload.get("processing_version") != VERSION:
                raise RuntimeError(
                    f"Pack {pack_path.name} has incompatible processing version: "
                    f"{payload.get('processing_version')}"
                )
            per_pid = defaultdict(set)
            for item in payload.get("files", []):
                rel = str(item.get("relative_path", ""))
                parts = Path(rel).parts
                if len(parts) >= 3 and parts[0] == "participants":
                    per_pid[parts[1]].add(Path(*parts[2:]).name)
            for pid in payload.get("participant_ids", []):
                pid = str(pid)
                if pid in index:
                    raise RuntimeError(f"Participant {pid} appears in multiple published packs")
                missing = set(REQUIRED_OUTPUTS) - per_pid.get(pid, set())
                if missing:
                    raise RuntimeError(f"Published pack {pack_path.name} missing outputs for {pid}: {sorted(missing)}")
                index[pid] = {"pack_path": pack_path, "files": per_pid[pid]}
        return index

    def refresh_reports(self, include_detail=False):
        """Rebuild cumulative cohort reports by reading compressed packs in place."""
        feature_rows, qc_rows = [], []
        event_rows, interval_rows, segment_rows = [], [], []
        channel_rows, component_rows = [], []

        committed = load_table(self.status_path)
        allowed = set()
        if not committed.empty and {"participant_id", "status", "processing_version"}.issubset(committed.columns):
            good = committed[
                committed["status"].astype(str).isin(TERMINAL_STATUSES)
                & committed["processing_version"].astype(str).eq(VERSION)
            ]
            allowed = set(good["participant_id"].astype(str))

        for pack_path in sorted(self.chunks.glob("participants_*.hbnpack")):
            with _open_hbnpack_zip(pack_path) as zf:
                pack_payload = json.loads(zf.read("__meta__/manifest.json").decode("utf-8"))
                for pid in sorted(set(map(str, pack_payload.get("participant_ids", []))) & allowed):
                    prefix = f"participants/{pid}/"
                    def read_member(name):
                        path = prefix + name
                        try:
                            return zf.read(path)
                        except KeyError:
                            return None

                    for name, target in [("features.json", feature_rows), ("qc.json", qc_rows)]:
                        payload = read_member(name)
                        if payload:
                            try:
                                target.append(json.loads(payload.decode("utf-8")))
                            except Exception as exc:
                                raise ValueError("invalid packed report JSON") from exc

                    if include_detail:
                        for name, target in [
                            ("events.csv", event_rows), ("interval_qc.csv", interval_rows),
                            ("segment_qc.csv", segment_rows), ("channel_qc.csv", channel_rows),
                            ("ica_components.csv", component_rows),
                        ]:
                            payload = read_member(name)
                            if payload:
                                try:
                                    tab = pd.read_csv(io.BytesIO(payload))
                                    if not tab.empty:
                                        target.extend(tab.to_dict("records"))
                                except Exception as exc:
                                    raise ValueError("invalid packed report CSV") from exc

        atomic_csv(pd.DataFrame(feature_rows), self.feature_path)
        atomic_csv(pd.DataFrame(qc_rows), self.stage / "reports" / "participant_qc_summary.csv")

        # Preserve a visible 592-row roster at every checkpoint. Participants with
        # failed / not-yet-run processing remain in this table with an explicit
        # status; they are never silently removed from the authoritative cohort.
        roster_cols = [c for c in [
            "participant_id", "diagnosis", "target", "cohort_block", "data_location"
        ] if c in self.cohort.columns]
        roster = self.cohort[roster_cols].copy()
        if "target" not in roster.columns:
            roster["target"] = roster["diagnosis"].map({"ADHD": 1, "NoDX": 0})
        roster["format"] = roster["participant_id"].map(lambda pid: self.file_map[str(pid)]["format"])
        roster["source_path"] = roster["participant_id"].map(lambda pid: str(self.file_map[str(pid)]["path"]))

        status_fields = [c for c in [
            "participant_id", "status", "processing_version", "error", "elapsed_seconds",
            "processing_started_at", "processing_finished_at", "run_position"
        ] if c in committed.columns]
        status_view = committed[status_fields].copy() if status_fields else pd.DataFrame(columns=["participant_id"])
        if not status_view.empty:
            status_view = status_view[status_view["processing_version"].astype(str).eq(VERSION)] if "processing_version" in status_view else status_view.iloc[0:0]
            status_view = status_view.drop_duplicates("participant_id", keep="last")
            status_view = status_view.rename(columns={
                "status": "preprocessing_status", "error": "processing_error"
            })
        roster = roster.merge(status_view, on="participant_id", how="left", validate="one_to_one")
        roster["preprocessing_status"] = roster.get("preprocessing_status", pd.Series(index=roster.index, dtype=object)).fillna("NOT_STARTED")
        if "processing_error" not in roster:
            roster["processing_error"] = ""
        roster["processing_error"] = roster["processing_error"].fillna("")
        roster["feature_output_packed"] = roster["participant_id"].astype(str).map(
            lambda pid: pid in self.pack_index and set(REQUIRED_OUTPUTS).issubset(self.pack_index[pid]["files"])
        )
        roster["processing_complete"] = (
            roster["preprocessing_status"].astype(str).isin(TERMINAL_STATUSES)
            & roster["feature_output_packed"].astype(bool)
        )
        if len(roster) != EXPECTED_N or roster["participant_id"].astype(str).nunique() != EXPECTED_N:
            raise RuntimeError(
                f"Full-cohort status report lost participant rows: {len(roster)} rows / "
                f"{roster['participant_id'].astype(str).nunique()} unique; expected {EXPECTED_N}."
            )
        roster.to_csv(self.stage / "reports" / "cohort_processing_status_592.csv", index=False)

        if include_detail:
            atomic_csv(pd.DataFrame(event_rows), self.stage / "reports" / "events_all.csv")
            atomic_csv(pd.DataFrame(interval_rows), self.stage / "reports" / "interval_qc_all.csv")
            atomic_csv(pd.DataFrame(segment_rows), self.stage / "reports" / "segment_qc_all.csv")
            atomic_csv(pd.DataFrame(channel_rows), self.stage / "reports" / "channel_qc_all.csv")
            atomic_csv(pd.DataFrame(component_rows), self.stage / "reports" / "ica_components_all.csv")

    def save_status(self, result, append_log=True):
        upsert_row(self.status_path, result)
        if append_log:
            log = load_table(self.log_path)
            new = {**json_safe(result), "logged_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
            if log.empty:
                log = pd.DataFrame([new])
            else:
                # Build from records rather than assigning a new DataFrame row;
                # this avoids pandas' changing empty/all-NA concatenation behavior.
                for col in new:
                    if col not in log.columns:
                        log[col] = np.nan
                row_values = {col: new.get(col, np.nan) for col in log.columns}
                log = pd.DataFrame.from_records(
                    log.to_dict(orient="records") + [row_values], columns=log.columns
                )
            atomic_csv(log, self.log_path)

    def _write_participant_pack(self, participant_ids, pack_path):
        """Write an HBNPACK directly, avoiding a second full-size temp-file copy."""
        participant_ids = sorted(set(map(str, participant_ids)))
        if not participant_ids:
            return None
        pack_path = Path(pack_path)
        pack_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_pack = pack_path.with_name(pack_path.name + ".tmp")
        manifest_rows = []

        try:
            # HBNPACK is PACK_MAGIC followed by an ordinary ZIP archive. Write the
            # ZIP directly after the header instead of writing an intermediate ZIP
            # and copying the entire payload a second time.
            with open(tmp_pack, "wb") as raw_dst:
                raw_dst.write(PACK_MAGIC)
                with zipfile.ZipFile(raw_dst, "w", compression=zipfile.ZIP_STORED) as zf:
                    for pid in participant_ids:
                        pdir = self.stage / "participants" / pid
                        missing = [name for name in REQUIRED_OUTPUTS if not (pdir / name).is_file()]
                        if missing:
                            raise RuntimeError(f"Cannot pack {pid}; missing outputs: {missing}")
                        for file_path in sorted(pdir.rglob("*")):
                            if file_path.is_file():
                                arcname = file_path.relative_to(self.stage).as_posix()
                                digest = hashlib.sha256()
                                size_bytes = 0
                                with open(file_path, "rb") as source_handle:
                                    with zf.open(arcname, "w", force_zip64=True) as archive_handle:
                                        while True:
                                            block = source_handle.read(8 * 1024 * 1024)
                                            if not block:
                                                break
                                            archive_handle.write(block)
                                            digest.update(block)
                                            size_bytes += len(block)
                                manifest_rows.append({
                                    "participant_id": pid,
                                    "relative_path": arcname,
                                    "size_bytes": size_bytes,
                                    "sha256": digest.hexdigest(),
                                })
                    zf.writestr("__meta__/manifest.json", json.dumps({
                        "pack_name": pack_path.name,
                        "participant_ids": participant_ids,
                        "files": manifest_rows,
                        "processing_version": VERSION,
                    }, indent=2))
            os.replace(tmp_pack, pack_path)
            return pack_path
        finally:
            tmp_pack.unlink(missing_ok=True)

