"""Local audit port of the original EEG dataset audit (notebook cell 1)."""

import os
import re
import io
import json
import time
import hashlib
import zipfile
from pathlib import Path
from collections import defaultdict, Counter

import numpy as np
import pandas as pd
from scipy.signal import welch

import argparse

try:
    from .local_batch_io import checked_output, read_exclusions
except ImportError:
    from local_batch_io import checked_output, read_exclusions


EXPECTED_N = 592
EXPECTED_DIAGNOSIS = {"ADHD": 380, "NoDX": 212}
EXPECTED_FORMAT = {"SET": 521, "MAT": 71}

PROCESSING_VERSION = "HBN_EEG_PYTHON_V8_0_2026-11-17"
PACK_MAGIC = b"HBNPACK1\0"

REQUIRED_OUTPUTS = [
    "epochs.npz",
    "psd.npz",
    "features.json",
    "qc.json",
    "events.csv",
    "interval_qc.csv",
    "segment_qc.csv",
    "channel_qc.csv",
    "ica_components.csv",
]

REGION_COUNTS = {
    "frontal": 30,
    "central": 33,
    "temporal": 8,
    "parietal": 37,
    "occipital": 20,
}

TERMINAL_STATUSES = {
    "PROCESSED",
    "PROCESSED_WITH_QC_GAPS",
    "PROCESSED_NO_VALID_INTERVALS",
    "PROCESSED_EXPLORATORY_MAT",
}

def run_audit(*, release, raw_root, exclusions, output, verify_raw_hashes=False):
    """Read the authorized release and write the original reports privately."""
    OUTPUT_ROOT = Path(release).resolve(strict=True)
    RAW_INPUT_ROOT = Path(raw_root).resolve(strict=True)
    if not OUTPUT_ROOT.is_dir() or not RAW_INPUT_ROOT.is_dir():
        raise ValueError("both the release and raw input root must exist as directories")
    AUDIT_DIR = checked_output(output, sources=(OUTPUT_ROOT, RAW_INPUT_ROOT, Path(exclusions)))
    EXPECTED_EXCLUSIONS = read_exclusions(exclusions)
    VERIFY_RAW_SOURCE_HASHES = bool(verify_raw_hashes)
    AUDIT_DIR.mkdir(mode=0o700, exist_ok=False)

    def say(*args):
        # Original notebook printed participant rows. Keep records in approved files.
        pass

    def read_csv_optional(path):
        path = Path(path)

        if not path.is_file() or path.stat().st_size == 0:
            return pd.DataFrame()

        try:
            return pd.read_csv(path, low_memory=False)
        except pd.errors.EmptyDataError:
            return pd.DataFrame()


    def read_json_optional(path):
        path = Path(path)

        if not path.is_file():
            return {}

        try:
            return json.loads(path.read_text())
        except Exception as exc:
            return {
                "__READ_ERROR__": f"{type(exc).__name__}: {exc}"
            }


    def norm_id(x):
        if pd.isna(x):
            return ""
        return str(x).strip().upper()


    def safe_bool(x):
        if isinstance(x, (bool, np.bool_)):
            return bool(x)

        if x is None or (
            isinstance(x, float) and np.isnan(x)
        ):
            return False

        return str(x).strip().lower() in {
            "true", "1", "yes", "y"
        }


    def as_float(x):
        try:
            value = float(x)
            return value if np.isfinite(value) else np.nan
        except Exception:
            return np.nan


    def sha256_path(path, chunk=8 * 1024 * 1024):
        h = hashlib.sha256()

        with open(path, "rb") as f:
            while True:
                block = f.read(chunk)

                if not block:
                    break

                h.update(block)

        return h.hexdigest()


    def sha256_zip_member(zf, member, chunk=8 * 1024 * 1024):
        h = hashlib.sha256()
        total = 0

        with zf.open(member, "r") as f:
            while True:
                block = f.read(chunk)

                if not block:
                    break

                h.update(block)
                total += len(block)

        return total, h.hexdigest()


    def read_pack_member_json(zf, pid, name):
        member = f"participants/{pid}/{name}"
        return json.loads(zf.read(member).decode("utf-8"))


    def read_pack_member_csv(zf, pid, name):
        member = f"participants/{pid}/{name}"

        try:
            payload = zf.read(member)
        except KeyError:
            return pd.DataFrame()

        if not payload.strip():
            return pd.DataFrame()

        try:
            return pd.read_csv(
                io.BytesIO(payload),
                low_memory=False
            )
        except pd.errors.EmptyDataError:
            return pd.DataFrame()


    def latest_rows(
        df,
        id_col="participant_id",
        time_cols=None
    ):
        if df.empty or id_col not in df.columns:
            return {}

        out = df.copy()
        out[id_col] = out[id_col].map(norm_id)
        out = out[out[id_col] != ""]

        sort_cols = []

        if time_cols:
            for col in time_cols:
                if col in out.columns:
                    temp = f"__sort_{col}"
                    out[temp] = pd.to_datetime(
                        out[col],
                        errors="coerce",
                        utc=True
                    )
                    sort_cols.append(temp)

        if sort_cols:
            out = out.sort_values(
                sort_cols,
                kind="stable",
                na_position="first"
            )

        out = out.drop_duplicates(
            id_col,
            keep="last"
        )

        return {
            row[id_col]: row.to_dict()
            for _, row in out.iterrows()
        }


    def open_hbnpack(path):
        raw = open(path, "rb")

        try:
            magic = raw.read(len(PACK_MAGIC))

            if magic != PACK_MAGIC:
                raise ValueError(
                    f"Invalid HBNPACK header: {Path(path).name}"
                )

            raw.seek(len(PACK_MAGIC))
            zf = zipfile.ZipFile(raw, "r")

            return raw, zf

        except Exception:
            raw.close()
            raise


    def source_inventory_scan(root):
        """
        Mirror the V8 raw source inventory patterns.
        This lists source files but does not load EEG signals.
        """

        found = defaultdict(
            lambda: {"SET": [], "MAT": []}
        )

        if not root.is_dir():
            return found

        for folder in (
            "participants",
            "participants_additions"
        ):
            base = root / folder

            if not base.exists():
                continue

            for path in base.rglob(
                "*_task-RestingState_eeg.set"
            ):
                match = re.search(
                    r"sub-(NDAR[A-Z0-9]+)",
                    str(path),
                    re.I
                )

                if match:
                    found[match.group(1).upper()]["SET"].append(path)

            for path in base.rglob("RestingState.mat"):
                match = re.search(
                    r"sub-(NDAR[A-Z0-9]+)",
                    str(path),
                    re.I
                )

                if match:
                    found[match.group(1).upper()]["MAT"].append(path)

        return found


    def sidecar_for_set(set_path):
        path = Path(set_path)

        stem = (
            path.stem[:-4]
            if path.stem.endswith("_eeg")
            else path.stem
        )

        return path.parent / f"{stem}_channels.tsv"


    # ----------------------- PARTICIPANT ARTIFACT AUDIT --------------------

    def audit_npz_and_qc(
        zf,
        pid,
        diagnosis,
        fmt,
        status_row,
        pack_files
    ):
        """
        Checks:
          - participant identity and processing version
          - V8 format-specific metadata
          - epochs NPZ arrays and channel metadata
          - event and interval QC
          - channel QC and ICA audit
          - PSD tensor integrity
          - independent Welch PSD recomputation
        """

        issues = []
        warnings_list = []

        result = {
            "participant_id": pid,
            "diagnosis": diagnosis,
            "format": fmt,
            "processing_status": str(
                status_row.get("status", "NO_STATUS_ROW")
            ),
            "processing_error": str(
                status_row.get("error", "") or ""
            ),
            "artifact_checks_ok": False,
            "training_candidate_set": False,
            "training_candidate_mat_exploratory": False,
            "n_epochs": np.nan,
            "n_channels": np.nan,
            "EO_epochs": np.nan,
            "EC_epochs": np.nan,
            "EO_condition_usable": np.nan,
            "EC_condition_usable": np.nan,
            "paired_reactivity_usable": np.nan,
            "EO_clean_seconds": np.nan,
            "EC_clean_seconds": np.nan,
            "matched_clean_seconds": np.nan,
            "qc_status": "",
            "cleaning_method": "",
            "unit_status": "",
            "channel_mapping_status": "",
            "reference_status": "",
            "source_sha256_in_qc": "",
            "psd_recomputed_match": False,
            "pack_files_present": len(
                set(REQUIRED_OUTPUTS) & set(pack_files)
            ),
            "audit_issues": "",
            "audit_warnings": "",
        }

        missing = sorted(
            set(REQUIRED_OUTPUTS) - set(pack_files)
        )

        if missing:
            issues.append(
                "MISSING_REQUIRED_FILES:" + "|".join(missing)
            )
            result["audit_issues"] = " ; ".join(issues)
            return result

        try:
            qc = read_pack_member_json(
                zf, pid, "qc.json"
            )

            feat = read_pack_member_json(
                zf, pid, "features.json"
            )

            result["qc_status"] = str(qc.get("status", ""))
            result["cleaning_method"] = str(
                qc.get("cleaning_method", "")
            )
            result["unit_status"] = str(
                qc.get("unit_status", "")
            )
            result["channel_mapping_status"] = str(
                qc.get("channel_mapping_status", "")
            )
            result["reference_status"] = str(
                qc.get("reference_status", "")
            )
            result["source_sha256_in_qc"] = str(
                qc.get("source_sha256", "")
            )

            # Identity, diagnosis, version and format.
            for label, obj in (
                ("QC", qc),
                ("FEATURES", feat)
            ):
                if obj.get("participant_id") != pid:
                    issues.append(
                        f"{label}_PARTICIPANT_ID_MISMATCH"
                    )

                if str(
                    obj.get("processing_version", "")
                ) != PROCESSING_VERSION:
                    issues.append(
                        f"{label}_VERSION_MISMATCH"
                    )

                if str(obj.get("format", fmt)) != fmt:
                    issues.append(
                        f"{label}_FORMAT_MISMATCH"
                    )

            if str(qc.get("diagnosis", diagnosis)) != diagnosis:
                issues.append("QC_DIAGNOSIS_MISMATCH")

            if str(feat.get("diagnosis", diagnosis)) != diagnosis:
                issues.append("FEATURE_DIAGNOSIS_MISMATCH")

            # Recorded preprocessing metadata.
            if as_float(qc.get("sampling_hz")) != 500.0:
                issues.append("RAW_SAMPLING_RATE_NOT_500_HZ")

            if as_float(qc.get("output_sampling_hz")) != 250.0:
                issues.append("OUTPUT_SAMPLING_RATE_NOT_250_HZ")

            if qc.get("final_filter_hz") != [0.5, 45.0]:
                issues.append("FILTER_METADATA_NOT_0P5_45_HZ")

            if as_float(qc.get("notch_hz")) != 60.0:
                issues.append("NOTCH_METADATA_NOT_60_HZ")

            if as_float(qc.get("finite_fraction")) != 1.0:
                issues.append("RAW_FINITE_FRACTION_NOT_1")

            if not re.fullmatch(
                r"[0-9a-fA-F]{64}",
                result["source_sha256_in_qc"]
            ):
                issues.append("SOURCE_SHA256_MISSING_OR_INVALID")

            # -------------------- EPOCHS NPZ --------------------

            epochs_bytes = zf.read(
                f"participants/{pid}/epochs.npz"
            )

            with np.load(
                io.BytesIO(epochs_bytes),
                allow_pickle=False
            ) as epz:

                required_keys = {
                    "epochs",
                    "conditions",
                    "cycles",
                    "offsets_s",
                    "interval_ids",
                    "channel_names",
                    "signal_scale",
                }

                if not required_keys.issubset(set(epz.files)):
                    issues.append("EPOCH_NPZ_KEYS_INCOMPLETE")

                    ep = np.empty((0, 0, 0))
                    conditions = np.asarray([])
                    cycles = np.asarray([])
                    offsets = np.asarray([])
                    channel_names = np.asarray([])
                    interval_ids = np.asarray([])
                    signal_scale = ""

                else:
                    ep = np.asarray(epz["epochs"])
                    conditions = np.asarray(
                        epz["conditions"]
                    ).astype(str)

                    cycles = np.asarray(epz["cycles"])
                    offsets = np.asarray(
                        epz["offsets_s"],
                        dtype=float
                    )

                    interval_ids = np.asarray(
                        epz["interval_ids"]
                    ).astype(str)

                    channel_names = np.asarray(
                        epz["channel_names"]
                    ).astype(str)

                    scale_array = np.asarray(
                        epz["signal_scale"]
                    ).reshape(-1)

                    signal_scale = (
                        str(scale_array[0])
                        if len(scale_array)
                        else ""
                    )

            if ep.ndim != 3:
                issues.append(
                    f"EPOCH_ARRAY_NDIM_{ep.ndim}_NOT_3"
                )
                n_epochs, n_channels, n_samples = 0, 0, 0

            else:
                n_epochs, n_channels, n_samples = ep.shape

            result["n_epochs"] = int(n_epochs)
            result["n_channels"] = int(n_channels)

            if n_samples != 1000:
                issues.append(
                    f"EPOCH_LENGTH_{n_samples}_NOT_1000_SAMPLES"
                )

            if len(channel_names) != n_channels:
                issues.append(
                    "EPOCH_CHANNEL_NAMES_LENGTH_MISMATCH"
                )

            if not np.isfinite(ep).all():
                issues.append("EPOCH_ARRAY_HAS_NAN_OR_INF")

            if (
                len(conditions) != n_epochs
                or len(cycles) != n_epochs
                or len(offsets) != n_epochs
            ):
                issues.append("EPOCH_METADATA_LENGTH_MISMATCH")

            if len(interval_ids) != n_epochs:
                issues.append(
                    "EPOCH_INTERVAL_IDS_LENGTH_MISMATCH"
                )

            if n_epochs:
                if not set(conditions).issubset({"EO", "EC"}):
                    issues.append("EPOCH_HAS_UNKNOWN_CONDITION")

                try:
                    cycle_int = cycles.astype(int)

                    if not set(cycle_int.tolist()).issubset(
                        {1, 2, 3, 4, 5}
                    ):
                        issues.append(
                            "EPOCH_HAS_CYCLE_OUTSIDE_1_TO_5"
                        )

                except Exception:
                    issues.append(
                        "EPOCH_CYCLE_VALUES_NOT_INTEGER"
                    )

                if not np.isfinite(offsets).all():
                    issues.append("EPOCH_OFFSETS_NOT_FINITE")

                if (
                    np.any(ep == 0)
                    and np.all(np.std(ep, axis=(1, 2)) == 0)
                ):
                    issues.append(
                        "ONE_OR_MORE_ENTIRE_EPOCHS_CONSTANT_ZERO"
                    )

            result["EO_epochs"] = int(
                np.sum(conditions == "EO")
            ) if len(conditions) else 0

            result["EC_epochs"] = int(
                np.sum(conditions == "EC")
            ) if len(conditions) else 0

            # -------------------- SET-SPECIFIC CHECKS --------------------

            if fmt == "SET":
                if signal_scale != "volts":
                    issues.append("SET_SIGNAL_SCALE_NOT_VOLTS")

                if n_channels < 64 or n_channels > 128:
                    issues.append(
                        f"SET_CHANNEL_COUNT_OUT_OF_RANGE_{n_channels}"
                    )

                if any(
                    not re.fullmatch(
                        r"E(?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])",
                        c
                    )
                    for c in channel_names
                ):
                    issues.append(
                        "SET_CHANNEL_NAMES_NOT_E1_TO_E128"
                    )

                if qc.get("unit_status") != (
                    "VERIFIED_MICROVOLTS_FROM_CHANNELS_TSV"
                ):
                    issues.append(
                        "SET_MICROVOLT_UNIT_PROVENANCE_NOT_VERIFIED"
                    )

                if qc.get("channel_mapping_status") != (
                    "VERIFIED_SET_CHANNELS_TSV_AND_GSN_HYDROCEL_129"
                ):
                    issues.append(
                        "SET_CHANNEL_MAPPING_PROVENANCE_NOT_VERIFIED"
                    )

                if "average reference" not in str(
                    qc.get("reference_status", "")
                ).lower():
                    issues.append(
                        "SET_REFERENCE_PROVENANCE_NOT_AVERAGE_REFERENCE"
                    )

                if result["cleaning_method"] != (
                    "MNE_PICARD_EXTENDED_INFOMAX_ICA_ICLABEL"
                ):
                    issues.append(
                        "SET_CLEANING_METHOD_TAG_MISMATCH"
                    )

            # -------------------- MAT-SPECIFIC CHECKS --------------------

            elif fmt == "MAT":
                if signal_scale != "unknown_native_numeric_scale":
                    issues.append(
                        "MAT_SIGNAL_SCALE_NOT_UNKNOWN_NATIVE"
                    )

                if n_channels < 64 or n_channels > 129:
                    issues.append(
                        f"MAT_CHANNEL_COUNT_OUT_OF_RANGE_{n_channels}"
                    )

                if any(
                    not re.fullmatch(r"MATROW[0-9]{3}", c)
                    for c in channel_names
                ):
                    issues.append(
                        "MAT_CHANNELS_NOT_ANONYMOUS_ROW_LABELS"
                    )

                if qc.get("unit_status") != (
                    "UNKNOWN_NATIVE_UNITS_NO_CONVERSION"
                ):
                    issues.append(
                        "MAT_UNIT_STATUS_NOT_UNKNOWN_NATIVE"
                    )

                if qc.get("channel_mapping_status") != (
                    "UNVERIFIED_ANONYMOUS_CHANNEL_INDEX"
                ):
                    issues.append(
                        "MAT_CHANNEL_MAPPING_NOT_MARKED_ANONYMOUS"
                    )

                if qc.get("reference_status") != (
                    "UNKNOWN_ORIGINAL_REFERENCE_PRESERVED_NO_REREFERENCE"
                ):
                    issues.append(
                        "MAT_REFERENCE_NOT_MARKED_UNKNOWN_PRESERVED"
                    )

                if qc.get("spatial_features_allowed") is not False:
                    issues.append(
                        "MAT_SPATIAL_FEATURES_NOT_DISABLED"
                    )

                if qc.get("absolute_power_allowed") is not False:
                    issues.append(
                        "MAT_ABSOLUTE_POWER_NOT_DISABLED"
                    )

                if result["cleaning_method"] != (
                    "FILTER_AND_RESIDUAL_SEGMENT_QC_ONLY_ANONYMOUS_MAT"
                ):
                    issues.append(
                        "MAT_CLEANING_METHOD_TAG_MISMATCH"
                    )

                if feat.get(
                    "mat_global_features_exploratory_only"
                ) is not True:
                    issues.append(
                        "MAT_FEATURES_NOT_MARKED_EXPLORATORY"
                    )

                if feat.get("regional_features_allowed") is not False:
                    issues.append(
                        "MAT_REGIONAL_FEATURES_NOT_DISABLED"
                    )

                forbidden = [
                    key for key in feat
                    if re.search(
                        r"(?:^|_)(?:frontal|central|temporal|parietal|occipital|posterior)_",
                        str(key),
                        re.I
                    )
                    or re.search(
                        r"coverage_(?:frontal|central|temporal|parietal|occipital)",
                        str(key),
                        re.I
                    )
                ]

                if forbidden:
                    issues.append(
                        "MAT_HAS_SPATIAL_FEATURE_KEYS:"
                        + "|".join(forbidden[:8])
                    )

            else:
                issues.append("UNKNOWN_FORMAT")

            # -------------------- CHANNEL QC --------------------

            chq = read_pack_member_csv(
                zf, pid, "channel_qc.csv"
            )

            if fmt == "SET":
                if chq.empty:
                    issues.append("SET_CHANNEL_QC_EMPTY")

                else:
                    if len(chq) != 128:
                        issues.append(
                            f"SET_CHANNEL_QC_ROWS_{len(chq)}_NOT_128"
                        )

                    if (
                        "channel" not in chq.columns
                        or "status" not in chq.columns
                    ):
                        issues.append(
                            "SET_CHANNEL_QC_COLUMNS_MISSING"
                        )

                    else:
                        good = set(
                            chq.loc[
                                chq["status"].astype(str).eq(
                                    "GOOD_MEASURED"
                                ),
                                "channel"
                            ].astype(str)
                        )

                        if good != set(channel_names):
                            issues.append(
                                "SET_GOOD_CHANNEL_QC_DOES_NOT_MATCH_EPOCH_CHANNELS"
                            )

                        if "Cz" in set(
                            chq["channel"].astype(str)
                        ):
                            issues.append(
                                "SET_CHANNEL_QC_INCLUDES_CZ"
                            )

                    if (
                        "region" in chq.columns
                        and "status" in chq.columns
                    ):
                        for region, expected in REGION_COUNTS.items():
                            n_good = int(
                                (
                                    (chq["region"].astype(str) == region)
                                    & (
                                        chq["status"].astype(str)
                                        == "GOOD_MEASURED"
                                    )
                                ).sum()
                            )

                            cov = as_float(
                                feat.get(
                                    f"coverage_{region}",
                                    feat.get(f"{region}_coverage")
                                )
                            )

                            if (
                                np.isfinite(cov)
                                and not np.isclose(
                                    cov,
                                    n_good / expected,
                                    atol=1e-6
                                )
                            ):
                                issues.append(
                                    f"SET_{region.upper()}_COVERAGE_MISMATCH"
                                )

            elif fmt == "MAT":
                if chq.empty:
                    issues.append("MAT_CHANNEL_QC_EMPTY")

                elif (
                    "status" not in chq.columns
                    or "channel" not in chq.columns
                ):
                    issues.append(
                        "MAT_CHANNEL_QC_COLUMNS_MISSING"
                    )

                else:
                    retained = chq[
                        chq["status"].astype(str)
                        == "ANONYMOUS_MEASURED_NO_SPATIAL_QC"
                    ]

                    removed = chq[
                        chq["status"].astype(str)
                        == "FULL_RECORDING_CONSTANT_ROW_REMOVED"
                    ]

                    if len(retained) != n_channels:
                        issues.append(
                            "MAT_RETAINED_CHANNEL_QC_COUNT_MISMATCH"
                        )

                    if set(
                        retained["channel"].astype(str)
                    ) != set(channel_names):
                        issues.append(
                            "MAT_RETAINED_CHANNEL_QC_NAMES_MISMATCH"
                        )

                    if len(retained) + len(removed) != 129:
                        issues.append(
                            "MAT_CHANNEL_QC_DOES_NOT_ACCOUNT_FOR_129_INPUT_ROWS"
                        )

                    if "original_mat_row_index_1based" in chq.columns:
                        indices = (
                            pd.to_numeric(
                                chq["original_mat_row_index_1based"],
                                errors="coerce"
                            )
                            .dropna()
                            .astype(int)
                            .tolist()
                        )

                        if sorted(indices) != list(range(1, 130)):
                            issues.append(
                                "MAT_ORIGINAL_ROW_INDICES_NOT_A_COMPLETE_1_TO_129_SET"
                            )

            # -------------------- EVENTS / INTERVALS --------------------

            events = read_pack_member_csv(
                zf, pid, "events.csv"
            )

            intervals = read_pack_member_csv(
                zf, pid, "interval_qc.csv"
            )

            segments = read_pack_member_csv(
                zf, pid, "segment_qc.csv"
            )

            ica = read_pack_member_csv(
                zf, pid, "ica_components.csv"
            )

            if len(intervals) != 10:
                issues.append(
                    f"INTERVAL_QC_ROWS_{len(intervals)}_NOT_10"
                )

            if (
                not intervals.empty
                and {"condition", "cycle"}.issubset(intervals.columns)
            ):
                condition_counts = Counter(
                    intervals["condition"].astype(str)
                )

                if condition_counts != Counter({"EO": 5, "EC": 5}):
                    issues.append(
                        "INTERVAL_QC_NOT_FIVE_EO_AND_FIVE_EC"
                    )

                cycles_found = set(
                    pd.to_numeric(
                        intervals["cycle"],
                        errors="coerce"
                    )
                    .dropna()
                    .astype(int)
                )

                if cycles_found != {1, 2, 3, 4, 5}:
                    issues.append(
                        "INTERVAL_QC_CYCLES_NOT_1_TO_5"
                    )

                if "n_accepted_4s_epochs" in intervals.columns:
                    n_interval_epochs = int(
                        pd.to_numeric(
                            intervals["n_accepted_4s_epochs"],
                            errors="coerce"
                        ).fillna(0).sum()
                    )

                    if n_interval_epochs != n_epochs:
                        issues.append(
                            "INTERVAL_QC_ACCEPTED_EPOCH_COUNT_MISMATCH"
                        )

                required_interval_cols = {
                    "condition",
                    "cycle",
                    "start_s",
                    "duration_s"
                }

                if required_interval_cols.issubset(intervals.columns):
                    for _, interval in intervals.iterrows():
                        cond = str(interval["condition"])

                        expected_offset = (
                            5.0 if cond == "EO"
                            else 15.0 if cond == "EC"
                            else np.nan
                        )

                        delta = (
                            as_float(interval.get("start_s"))
                            - as_float(
                                interval.get("instruction_onset_s")
                            )
                        )

                        if (
                            np.isfinite(expected_offset)
                            and not np.isclose(
                                delta,
                                expected_offset,
                                atol=1e-3
                            )
                        ):
                            issues.append(
                                "INTERVAL_START_OFFSET_MISMATCH"
                            )
                            break

                        if not np.isclose(
                            as_float(interval.get("duration_s")),
                            14.0,
                            atol=1e-3
                        ):
                            issues.append(
                                "INTERVAL_DURATION_NOT_14_SECONDS"
                            )
                            break

                if {
                    "condition",
                    "cycle",
                    "n_accepted_4s_epochs"
                }.issubset(intervals.columns):

                    for cond in ("EO", "EC"):
                        for cyc in range(1, 6):
                            expected_n = (
                                int(
                                    np.sum(
                                        (conditions == cond)
                                        & (cycles.astype(int) == cyc)
                                    )
                                )
                                if n_epochs
                                else 0
                            )

                            rows = intervals[
                                (
                                    intervals["condition"].astype(str)
                                    == cond
                                )
                                & (
                                    pd.to_numeric(
                                        intervals["cycle"],
                                        errors="coerce"
                                    )
                                    == cyc
                                )
                            ]

                            if len(rows) == 1:
                                saved_value = as_float(
                                    rows.iloc[0][
                                        "n_accepted_4s_epochs"
                                    ]
                                )

                                saved_n = (
                                    int(saved_value)
                                    if np.isfinite(saved_value)
                                    else 0
                                )

                                if saved_n != expected_n:
                                    issues.append(
                                        f"INTERVAL_EPOCH_MAPPING_MISMATCH_{cond}_C{cyc}"
                                    )

            if (
                not intervals.empty
                and "precheck_reason" in intervals.columns
            ):
                expected_segment_rows = (
                    int(
                        (
                            intervals["precheck_reason"]
                            .fillna("")
                            .astype(str)
                            == ""
                        ).sum()
                    )
                    * 7
                )

                if len(segments) != expected_segment_rows:
                    warnings_list.append(
                        f"SEGMENT_QC_ROWS_{len(segments)}_EXPECTED_{expected_segment_rows}_FROM_INTERVAL_PRECHECKS"
                    )

            if events.empty:
                issues.append("EVENTS_CSV_EMPTY")

            else:
                if "raw_code" in events.columns:
                    codes = (
                        events["raw_code"]
                        .astype(str)
                        .str.strip()
                    )

                    n20 = int((codes == "20").sum())
                    n30 = int((codes == "30").sum())

                    if n20 < 5 or n30 < 5:
                        warnings_list.append(
                            f"EVENT_MARKER_COUNTS_20_{n20}_30_{n30}_CHECK_RAW_EVENT_ENCODING"
                        )

                    if (
                        fmt == "MAT"
                        and {
                            "sample_1based",
                            "onset_s"
                        }.issubset(events.columns)
                    ):
                        for _, event in events.iterrows():
                            code = str(
                                event.get("raw_code", "")
                            ).strip()

                            sample = as_float(
                                event.get("sample_1based")
                            )

                            onset = as_float(
                                event.get("onset_s")
                            )

                            if (
                                code in {"20", "30"}
                                and np.isfinite(sample)
                                and np.isfinite(onset)
                            ):
                                expected_onset = (
                                    sample - 1
                                ) / 500.0

                                if not np.isclose(
                                    onset,
                                    expected_onset,
                                    atol=1e-6
                                ):
                                    issues.append(
                                        "MAT_EVENT_SAMPLE_TO_TIME_CONVERSION_MISMATCH"
                                    )
                                    break

            # -------------------- FEATURE / QC AGREEMENT --------------------

            condition_summary = qc.get(
                "condition_summary",
                {}
            )

            for cond in ("EO", "EC"):
                summary_row = condition_summary.get(
                    cond,
                    {}
                )

                usable = summary_row.get(
                    "condition_usable"
                )

                result[f"{cond}_condition_usable"] = (
                    bool(usable)
                    if usable is not None
                    else np.nan
                )

                clean_seconds = as_float(
                    summary_row.get("clean_seconds")
                )

                result[f"{cond}_clean_seconds"] = clean_seconds

                feature_usable = feat.get(
                    f"{cond}_condition_usable"
                )

                feature_seconds = as_float(
                    feat.get(f"{cond}_clean_seconds")
                )

                if (
                    usable is not None
                    and feature_usable is not None
                    and safe_bool(usable) != safe_bool(feature_usable)
                ):
                    issues.append(
                        f"{cond}_USABILITY_MISMATCH_BETWEEN_QC_AND_FEATURES"
                    )

                if (
                    np.isfinite(clean_seconds)
                    and np.isfinite(feature_seconds)
                    and not np.isclose(
                        clean_seconds,
                        feature_seconds,
                        atol=1e-4
                    )
                ):
                    issues.append(
                        f"{cond}_CLEAN_SECONDS_MISMATCH_BETWEEN_QC_AND_FEATURES"
                    )

            paired = condition_summary.get(
                "paired_reactivity_usable"
            )

            result["paired_reactivity_usable"] = (
                bool(paired)
                if paired is not None
                else np.nan
            )

            result["matched_clean_seconds"] = as_float(
                condition_summary.get("matched_clean_seconds")
            )

            if (
                paired is not None
                and feat.get("paired_reactivity_usable") is not None
                and safe_bool(paired)
                != safe_bool(feat.get("paired_reactivity_usable"))
            ):
                issues.append(
                    "PAIRED_REACTIVITY_MISMATCH_BETWEEN_QC_AND_FEATURES"
                )

            if fmt == "SET":
                for region in REGION_COUNTS:
                    cov = as_float(
                        feat.get(
                            f"coverage_{region}",
                            feat.get(f"{region}_coverage")
                        )
                    )

                    if (
                        not np.isfinite(cov)
                        or cov < 0
                        or cov > 1
                    ):
                        issues.append(
                            f"SET_{region.upper()}_COVERAGE_MISSING_OR_INVALID"
                        )

            # SET: ICA audit must exist and agree with feature counts.
            if fmt == "SET":
                if ica.empty:
                    issues.append("SET_ICA_COMPONENT_AUDIT_EMPTY")

                else:
                    required_ica_cols = {
                        "label",
                        "top_class_probability",
                        "excluded"
                    }

                    if not required_ica_cols.issubset(ica.columns):
                        issues.append(
                            "SET_ICA_AUDIT_COLUMNS_MISSING"
                        )

                    else:
                        probs = pd.to_numeric(
                            ica["top_class_probability"],
                            errors="coerce"
                        )

                        if (
                            probs.isna().any()
                            or ((probs < 0) | (probs > 1)).any()
                        ):
                            issues.append(
                                "SET_ICA_PROBABILITY_OUT_OF_RANGE"
                            )

                        excluded_n = int(
                            ica["excluded"].map(safe_bool).sum()
                        )

                        feature_removed = as_float(
                            feat.get("iclabel_components_removed")
                        )

                        if (
                            np.isfinite(feature_removed)
                            and excluded_n != int(feature_removed)
                        ):
                            issues.append(
                                "SET_ICA_EXCLUDED_COUNT_MISMATCH"
                            )

            elif fmt == "MAT" and not ica.empty:
                warnings_list.append(
                    "MAT_ICA_COMPONENT_TABLE_NOT_EMPTY; verify no ICA was accidentally applied"
                )

            # -------------------- PSD NPZ --------------------

            psd_bytes = zf.read(
                f"participants/{pid}/psd.npz"
            )

            with np.load(
                io.BytesIO(psd_bytes),
                allow_pickle=False
            ) as pz:

                required_psd_keys = {
                    "freqs_hz",
                    "epoch_psd",
                    "conditions",
                    "cycles",
                    "offsets_s",
                    "EO_mean_psd",
                    "EC_mean_psd",
                }

                if not required_psd_keys.issubset(set(pz.files)):
                    issues.append("PSD_NPZ_KEYS_INCOMPLETE")

                    freqs = np.asarray([])
                    saved_psd = np.empty((0, 0, 0))

                else:
                    freqs = np.asarray(
                        pz["freqs_hz"],
                        dtype=float
                    )

                    saved_psd = np.asarray(
                        pz["epoch_psd"]
                    )

                    psd_conditions = np.asarray(
                        pz["conditions"]
                    ).astype(str)

                    psd_cycles = np.asarray(
                        pz["cycles"]
                    )

                    psd_offsets = np.asarray(
                        pz["offsets_s"],
                        dtype=float
                    )

                    eo_mean_saved = np.asarray(
                        pz["EO_mean_psd"]
                    )

                    ec_mean_saved = np.asarray(
                        pz["EC_mean_psd"]
                    )

                if saved_psd.shape[:2] != (
                    n_epochs,
                    n_channels
                ):
                    issues.append(
                        "SAVED_EPOCH_PSD_SHAPE_MISMATCH"
                    )

                if len(freqs):
                    if (
                        len(freqs) != 501
                        or not np.allclose(
                            np.diff(freqs),
                            0.25,
                            atol=1e-6
                        )
                    ):
                        issues.append(
                            "PSD_FREQUENCY_GRID_NOT_501_BINS_AT_0P25_HZ"
                        )

                    if (
                        not np.isclose(freqs[0], 0.0, atol=1e-6)
                        or not np.isclose(freqs[-1], 125.0, atol=1e-6)
                    ):
                        issues.append(
                            "PSD_FREQUENCY_RANGE_NOT_0_TO_125_HZ"
                        )

                if not np.isfinite(saved_psd).all():
                    issues.append("SAVED_PSD_HAS_NAN_OR_INF")

                if (
                    saved_psd.size
                    and np.nanmin(saved_psd) < -1e-12
                ):
                    issues.append(
                        "SAVED_PSD_HAS_NEGATIVE_POWER"
                    )

                if (
                    len(conditions) == n_epochs
                    and len(psd_conditions) == n_epochs
                    and not np.array_equal(
                        conditions,
                        psd_conditions
                    )
                ):
                    issues.append(
                        "PSD_EPOCH_CONDITIONS_NOT_ALIGNED"
                    )

                if (
                    len(cycles) == n_epochs
                    and len(psd_cycles) == n_epochs
                    and not np.array_equal(
                        cycles,
                        psd_cycles
                    )
                ):
                    issues.append(
                        "PSD_EPOCH_CYCLES_NOT_ALIGNED"
                    )

                if (
                    len(offsets) == n_epochs
                    and len(psd_offsets) == n_epochs
                    and not np.allclose(
                        offsets,
                        psd_offsets,
                        atol=1e-6
                    )
                ):
                    issues.append(
                        "PSD_EPOCH_OFFSETS_NOT_ALIGNED"
                    )

                # Recompute each epoch's Welch PSD from the saved cleaned epochs.
                psd_match = False

                if (
                    n_epochs > 0
                    and n_samples == 1000
                    and saved_psd.shape
                    == (n_epochs, n_channels, 501)
                ):
                    calculated_freqs, calculated_psd = welch(
                        ep,
                        fs=250.0,
                        window="hann",
                        nperseg=1000,
                        noverlap=0,
                        axis=-1,
                        scaling="density"
                    )

                    psd_match = (
                        len(freqs) == len(calculated_freqs)
                        and np.allclose(
                            freqs,
                            calculated_freqs,
                            rtol=0,
                            atol=1e-7
                        )
                        and np.allclose(
                            saved_psd,
                            calculated_psd,
                            rtol=2e-3,
                            atol=1e-20
                        )
                    )

                    if not psd_match:
                        issues.append(
                            "RECOMPUTED_WELCH_PSD_DOES_NOT_MATCH_SAVED_PSD"
                        )

                elif n_epochs == 0:
                    psd_match = (
                        saved_psd.size == 0
                        and freqs.size == 0
                    )

                    if not psd_match:
                        issues.append(
                            "EMPTY_EPOCH_PSD_LAYOUT_UNEXPECTED"
                        )

                else:
                    issues.append(
                        "PSD_RECOMPUTATION_SKIPPED_DUE_TO_SHAPE"
                    )

                result["psd_recomputed_match"] = bool(
                    psd_match
                )

                # Recompute the equal-weight cycle PSD summaries.
                for cond, saved_mean in (
                    ("EO", eo_mean_saved),
                    ("EC", ec_mean_saved)
                ):
                    usable = safe_bool(
                        feat.get(f"{cond}_condition_usable")
                    )

                    if usable and n_epochs:
                        cycle_psds = []

                        for cyc in sorted(
                            set(cycles.astype(int).tolist())
                        ):
                            selected = np.where(
                                (conditions == cond)
                                & (cycles.astype(int) == cyc)
                            )[0]

                            if len(selected):
                                cycle_psds.append(
                                    np.mean(
                                        saved_psd[selected],
                                        axis=0
                                    )
                                )

                        if cycle_psds:
                            expected_mean = np.mean(
                                np.stack(cycle_psds, axis=0),
                                axis=0
                            )

                            if (
                                saved_mean.shape != expected_mean.shape
                                or not np.allclose(
                                    saved_mean,
                                    expected_mean,
                                    rtol=2e-3,
                                    atol=1e-20
                                )
                            ):
                                issues.append(
                                    f"{cond}_CYCLE_WEIGHTED_MEAN_PSD_MISMATCH"
                                )

                    elif saved_mean.size:
                        issues.append(
                            f"{cond}_MEAN_PSD_PRESENT_WHEN_CONDITION_NOT_USABLE"
                        )

            # -------------------- STATUS / TRAINING FLAGS --------------------

            qc_status = str(qc.get("status", ""))
            manifest_status = str(status_row.get("status", ""))
            manifest_version = str(
                status_row.get("processing_version", "")
            )

            if (
                manifest_version
                and manifest_version not in {"nan", "None"}
                and manifest_version != PROCESSING_VERSION
            ):
                issues.append(
                    "PROCESSING_MANIFEST_VERSION_MISMATCH"
                )

            if (
                manifest_status
                and manifest_status not in {
                    "nan",
                    "None",
                    "NO_STATUS_ROW"
                }
                and qc_status != manifest_status
            ):
                issues.append(
                    "STATUS_MISMATCH_BETWEEN_PROCESSING_MANIFEST_AND_QC"
                )

            if qc_status not in TERMINAL_STATUSES:
                issues.append("QC_STATUS_NOT_TERMINAL")

            both_conditions = (
                safe_bool(feat.get("EO_condition_usable"))
                and safe_bool(feat.get("EC_condition_usable"))
            )

            paired_ok = safe_bool(
                feat.get("paired_reactivity_usable")
            )

            if fmt == "SET":
                region_ok = all(
                    as_float(
                        feat.get(
                            f"coverage_{region}",
                            feat.get(f"{region}_coverage")
                        )
                    ) >= 0.70
                    for region in REGION_COUNTS
                )

                result["training_candidate_set"] = bool(
                    n_epochs > 0
                    and both_conditions
                    and paired_ok
                    and region_ok
                    and not issues
                )

            elif fmt == "MAT":
                result[
                    "training_candidate_mat_exploratory"
                ] = bool(
                    n_epochs > 0
                    and both_conditions
                    and paired_ok
                    and not issues
                )

            result["artifact_checks_ok"] = (
                len(issues) == 0
            )

        except Exception as exc:
            issues.append(
                f"AUDIT_EXCEPTION:{type(exc).__name__}:{exc}"
            )
            result["artifact_checks_ok"] = False

        result["audit_issues"] = " ; ".join(issues)
        result["audit_warnings"] = " ; ".join(warnings_list)

        return result


    t0 = time.time()
    say("=" * 78)
    say("HBN EEG V8.0 — READ-ONLY FULL DATASET AUDIT")
    say("Output dataset:", OUTPUT_ROOT)
    say("Audit reports:", AUDIT_DIR)
    say("=" * 78)

    required_paths = [
        "pipeline_config.json",
        "manifests/cohort_manifest_592.csv",
        "manifests/processing_manifest.csv",
        "manifests/raw_eeg_inventory_592.csv",
        "chunks",
    ]

    for required in required_paths:
        if not (OUTPUT_ROOT / required).exists():
            raise FileNotFoundError(
                f"Required output-dataset item missing: "
                f"{OUTPUT_ROOT / required}"
            )

    config = read_json_optional(
        OUTPUT_ROOT / "pipeline_config.json"
    )

    cohort = read_csv_optional(
        OUTPUT_ROOT / "manifests/cohort_manifest_592.csv"
    )

    inventory = read_csv_optional(
        OUTPUT_ROOT / "manifests/raw_eeg_inventory_592.csv"
    )

    status_df = read_csv_optional(
        OUTPUT_ROOT / "manifests/processing_manifest.csv"
    )

    log_df = read_csv_optional(
        OUTPUT_ROOT / "logs/processing_log.csv"
    )

    cohort_report = read_csv_optional(
        OUTPUT_ROOT / "reports/cohort_processing_status_592.csv"
    )

    feature_report = read_csv_optional(
        OUTPUT_ROOT / "reports/participant_features.csv"
    )

    qc_report = read_csv_optional(
        OUTPUT_ROOT / "reports/participant_qc_summary.csv"
    )

    exclusions = read_csv_optional(
        OUTPUT_ROOT / "manifests/excluded_missing_required_fields_3.csv"
    )

    if (
        cohort.empty
        or not {
            "participant_id",
            "diagnosis"
        }.issubset(cohort.columns)
    ):
        raise ValueError(
            "cohort_manifest_592.csv is missing or lacks "
            "participant_id/diagnosis."
        )

    cohort["participant_id"] = (
        cohort["participant_id"].map(norm_id)
    )

    cohort["diagnosis"] = (
        cohort["diagnosis"].astype(str).str.strip()
    )

    duplicate_cohort_ids = sorted(
        cohort.loc[
            cohort["participant_id"].duplicated(keep=False),
            "participant_id"
        ].unique()
    )

    if duplicate_cohort_ids:
        say(
            "WARNING: duplicate IDs in cohort manifest:",
            duplicate_cohort_ids[:30]
        )

        cohort = cohort.drop_duplicates(
            "participant_id",
            keep="first"
        ).copy()

    cohort_ids = set(cohort["participant_id"])

    diag_counts = cohort["diagnosis"].value_counts().to_dict()

    if len(cohort) != EXPECTED_N or len(cohort_ids) != EXPECTED_N:
        say(
            "WARNING: cohort count mismatch:",
            len(cohort),
            "rows;",
            len(cohort_ids),
            "unique IDs;",
            "expected",
            EXPECTED_N
        )

    if diag_counts != EXPECTED_DIAGNOSIS:
        say(
            "WARNING: diagnosis counts differ:",
            diag_counts,
            "expected",
            EXPECTED_DIAGNOSIS
        )

    if (
        not inventory.empty
        and "participant_id" in inventory.columns
    ):
        inventory["participant_id"] = (
            inventory["participant_id"].map(norm_id)
        )

        inventory_rows = latest_rows(inventory)

    else:
        inventory_rows = {}

    status_rows = latest_rows(
        status_df,
        time_cols=[
            "processing_finished_at",
            "processing_started_at"
        ]
    )

    log_rows = latest_rows(
        log_df,
        time_cols=[
            "logged_at",
            "processing_finished_at",
            "processing_started_at"
        ]
    )

    roster_rows = latest_rows(cohort_report)
    feature_rows = latest_rows(feature_report)
    qc_rows = latest_rows(qc_report)

    say("\nCOHORT / INVENTORY")
    say(
        "Cohort rows:",
        len(cohort),
        "| unique IDs:",
        len(cohort_ids),
        "| diagnoses:",
        diag_counts
    )

    say(
        "Raw inventory rows:",
        len(inventory),
        "| unique IDs:",
        len(inventory_rows)
    )

    say(
        "Processing manifest rows:",
        len(status_df),
        "| processing log rows:",
        len(log_df)
    )

    say(
        "Feature report rows:",
        len(feature_report),
        "| QC report rows:",
        len(qc_report)
    )

    say(
        "Config processing version:",
        config.get("processing_version")
    )

    excluded_ids_found = []
    excluded_manifest_ok = False

    if not exclusions.empty:
        id_col = next(
            (
                c for c in exclusions.columns
                if c.lower() in {
                    "participant_id",
                    "id",
                    "ndar_id"
                }
            ),
            None
        )

        if id_col:
            excluded_ids_found = sorted(
                exclusions[id_col].map(norm_id).tolist()
            )

            excluded_manifest_ok = (
                set(excluded_ids_found)
                == set(EXPECTED_EXCLUSIONS)
            )

        say(
            "Explicit exclusion manifest IDs:",
            excluded_ids_found
        )

        if not excluded_manifest_ok:
            say(
                "WARNING: exclusion manifest differs from "
                "the three documented V8 exclusions."
            )

    else:
        say(
            "WARNING: excluded_missing_required_fields_3.csv "
            "is missing or empty."
        )

    cohort_exclusion_overlap = sorted(
        cohort_ids & set(EXPECTED_EXCLUSIONS)
    )

    if cohort_exclusion_overlap:
        say(
            "WARNING: excluded IDs unexpectedly present in cohort:",
            cohort_exclusion_overlap
        )

    inventory_id_missing = sorted(
        cohort_ids - set(inventory_rows)
    )

    inventory_id_extra = sorted(
        set(inventory_rows) - cohort_ids
    )

    inventory_format_counts = (
        inventory["format"].value_counts().to_dict()
        if "format" in inventory
        else {}
    )

    if inventory_format_counts != EXPECTED_FORMAT:
        say(
            "WARNING: raw inventory format counts differ:",
            inventory_format_counts,
            "expected",
            EXPECTED_FORMAT
        )


    # ------------------------ FULL PACK INTEGRITY PASS ---------------------

    chunk_dir = OUTPUT_ROOT / "chunks"

    pack_paths = sorted(
        chunk_dir.glob("participants_*.hbnpack")
    )

    if not pack_paths:
        raise RuntimeError(
            f"No participants_*.hbnpack files found in {chunk_dir}"
        )

    pack_records = []
    pack_pid_map = defaultdict(list)
    pack_file_map = {}
    global_pack_errors = []

    n_manifest_files = 0
    n_hash_ok = 0
    n_hash_bad = 0
    n_hash_missing = 0

    say("\nPACK AUDIT")
    say(
        "Checking every HBNPACK member and its manifest SHA256."
    )
    say("Number of packs:", len(pack_paths))

    for pno, pack_path in enumerate(pack_paths, start=1):

        prec = {
            "pack_name": pack_path.name,
            "size_bytes": pack_path.stat().st_size,
            "participant_count": 0,
            "manifest_file_count": 0,
            "sha256_ok": 0,
            "sha256_bad": 0,
            "missing_members": 0,
            "extra_members": 0,
            "manifest_version": "",
            "pack_status": "OK",
            "errors": "",
        }

        errs = []
        raw_handle = None
        zf = None

        try:
            raw_handle, zf = open_hbnpack(pack_path)

            zip_names = zf.namelist()

            duplicates = [
                name
                for name, count in Counter(zip_names).items()
                if count > 1
            ]

            if duplicates:
                errs.append(
                    "DUPLICATE_ZIP_MEMBERS:"
                    + "|".join(duplicates[:5])
                )

            manifest_bytes = zf.read(
                "__meta__/manifest.json"
            )

            pack_manifest = json.loads(
                manifest_bytes.decode("utf-8")
            )

            pids = [
                norm_id(x)
                for x in pack_manifest.get(
                    "participant_ids",
                    []
                )
            ]

            pids = [pid for pid in pids if pid]

            prec["participant_count"] = len(pids)

            prec["manifest_version"] = str(
                pack_manifest.get("processing_version", "")
            )

            if prec["manifest_version"] != PROCESSING_VERSION:
                errs.append(
                    "PACK_PROCESSING_VERSION_MISMATCH"
                )

            if len(pids) != len(set(pids)):
                errs.append(
                    "DUPLICATE_IDS_INSIDE_PACK"
                )

            manifest_items = pack_manifest.get(
                "files",
                []
            )

            prec["manifest_file_count"] = len(
                manifest_items
            )

            manifest_paths = [
                str(item.get("relative_path", ""))
                for item in manifest_items
            ]

            if len(manifest_paths) != len(set(manifest_paths)):
                errs.append(
                    "DUPLICATE_PATHS_IN_PACK_MANIFEST"
                )

            actual_members = {
                name for name in zip_names
                if (
                    not name.endswith("/")
                    and not name.startswith("__meta__/")
                )
            }

            listed_members = set(manifest_paths)

            missing_members = sorted(
                listed_members - actual_members
            )

            extra_members = sorted(
                actual_members - listed_members
            )

            prec["missing_members"] = len(
                missing_members
            )

            prec["extra_members"] = len(
                extra_members
            )

            if missing_members:
                errs.append(
                    "MANIFEST_MEMBERS_ABSENT:"
                    + "|".join(missing_members[:5])
                )

            if extra_members:
                errs.append(
                    "UNMANIFESTED_MEMBERS:"
                    + "|".join(extra_members[:5])
                )

            # Hash every data member listed in the pack manifest.
            for item in manifest_items:
                rel = str(item.get("relative_path", ""))
                n_manifest_files += 1

                if not rel or rel not in actual_members:
                    n_hash_missing += 1
                    continue

                try:
                    expected_size = int(
                        item.get("size_bytes", -1)
                    )

                    info = zf.getinfo(rel)

                    if (
                        expected_size >= 0
                        and info.file_size != expected_size
                    ):
                        errs.append(
                            f"SIZE_MISMATCH:{rel}"
                        )

                    actual_size, digest = sha256_zip_member(
                        zf,
                        rel
                    )

                    if (
                        expected_size >= 0
                        and actual_size != expected_size
                    ):
                        errs.append(
                            f"READ_SIZE_MISMATCH:{rel}"
                        )

                    expected_hash = str(
                        item.get("sha256", "")
                    ).lower()

                    if (
                        expected_hash
                        and digest.lower() == expected_hash
                    ):
                        n_hash_ok += 1
                        prec["sha256_ok"] += 1

                    else:
                        n_hash_bad += 1
                        prec["sha256_bad"] += 1

                        errs.append(
                            f"SHA256_MISMATCH:{rel}"
                        )

                except Exception as exc:
                    n_hash_bad += 1
                    prec["sha256_bad"] += 1

                    errs.append(
                        f"MEMBER_READ_ERROR:{rel}:"
                        f"{type(exc).__name__}:{exc}"
                    )

            # Index participant membership and required file names.
            for pid in pids:
                pack_pid_map[pid].append(
                    pack_path.name
                )

                pid_files = {
                    Path(
                        str(item.get("relative_path", ""))
                    ).name
                    for item in manifest_items
                    if str(
                        item.get("relative_path", "")
                    ).startswith(
                        f"participants/{pid}/"
                    )
                }

                pack_file_map[
                    (pack_path.name, pid)
                ] = pid_files

            if errs:
                prec["pack_status"] = "ERROR"
                prec["errors"] = " ; ".join(errs[:30])

            say(
                f"[{pno}/{len(pack_paths)}] "
                f"{pack_path.name}: "
                f"{len(pids)} participants; "
                f"{prec['sha256_ok']} member hashes OK; "
                f"{prec['sha256_bad']} bad; "
                f"{prec['pack_status']}"
            )

        except Exception as exc:
            prec["pack_status"] = "UNREADABLE"

            prec["errors"] = (
                f"{type(exc).__name__}: {exc}"
            )

            global_pack_errors.append(
                f"{pack_path.name}: {prec['errors']}"
            )

            say(
                f"[{pno}/{len(pack_paths)}] "
                f"{pack_path.name}: UNREADABLE — "
                f"{prec['errors']}"
            )

        finally:
            if zf is not None:
                zf.close()

            if raw_handle is not None:
                raw_handle.close()

        pack_records.append(prec)


    pack_dup_ids = {
        pid
        for pid, packs in pack_pid_map.items()
        if len(packs) > 1
    }

    published_ids = set(pack_pid_map)

    orphan_packed_ids = sorted(
        published_ids - cohort_ids
    )

    missing_pack_ids = sorted(
        cohort_ids - published_ids
    )

    say("\nPACK INVENTORY")
    say(
        "Unique participant IDs across packs:",
        len(published_ids)
    )

    say(
        "Duplicate participant IDs across packs:",
        len(pack_dup_ids)
    )

    say(
        "Packed IDs not in 592-person cohort:",
        len(orphan_packed_ids)
    )

    say(
        "Cohort IDs absent from packs:",
        len(missing_pack_ids)
    )

    say(
        "Member hashes checked:",
        n_manifest_files,
        "| OK:",
        n_hash_ok,
        "| bad:",
        n_hash_bad,
        "| missing:",
        n_hash_missing
    )


    # --------------------- RAW SOURCE AVAILABILITY SCAN --------------------

    say("\nRAW SOURCE AVAILABILITY")

    raw_found = source_inventory_scan(
        RAW_INPUT_ROOT
    )

    raw_root_mounted = RAW_INPUT_ROOT.is_dir()

    say(
        "Raw input root mounted:",
        raw_root_mounted,
        "| root:",
        RAW_INPUT_ROOT
    )

    say(
        "Scanned raw source IDs:",
        len(raw_found)
    )


    # ---------------- PARTICIPANT-BY-PARTICIPANT AUDIT ---------------------

    participant_records = []

    for idx, row in enumerate(
        cohort.itertuples(index=False),
        start=1
    ):

        pid = norm_id(
            getattr(row, "participant_id")
        )

        diagnosis = str(
            getattr(row, "diagnosis")
        )

        inv = inventory_rows.get(pid, {})
        status_row = status_rows.get(pid, {})
        log_row = log_rows.get(pid, {})
        roster_row = roster_rows.get(pid, {})

        fmt = str(
            inv.get(
                "format",
                roster_row.get("format", "")
            )
        ).upper()

        if fmt not in {"SET", "MAT"}:
            fmt = str(
                roster_row.get("format", "")
            ).upper()

        raw_path = str(
            inv.get(
                "source_path",
                roster_row.get("source_path", "")
            ) or ""
        )

        raw_path_obj = (
            Path(raw_path)
            if raw_path
            else None
        )

        # Use a fresh source scan when the original input dataset is attached.
        set_paths = (
            raw_found[pid]["SET"]
            if pid in raw_found
            else []
        )

        mat_paths = (
            raw_found[pid]["MAT"]
            if pid in raw_found
            else []
        )

        if raw_root_mounted:
            source_exists = (
                len(set_paths) + len(mat_paths) == 1
            )

            source_ambiguous = (
                len(set_paths) + len(mat_paths) > 1
            )

            if len(set_paths) == 1:
                fmt_current = "SET"
                current_source = set_paths[0]

            elif len(mat_paths) == 1:
                fmt_current = "MAT"
                current_source = mat_paths[0]

            else:
                fmt_current = fmt
                current_source = None

        else:
            source_exists = bool(
                raw_path_obj and raw_path_obj.is_file()
            )

            source_ambiguous = False
            fmt_current = fmt

            current_source = (
                raw_path_obj
                if source_exists
                else None
            )

        source_sidecar_exists = None
        source_fdt_exists = None
        reclaimable = None
        source_reason = ""

        if source_ambiguous:
            source_reason = (
                "RAW_SOURCE_AMBIGUOUS_MULTIPLE_FILES"
            )
            reclaimable = False

        elif not raw_root_mounted and not source_exists:
            source_reason = (
                "RAW_INPUT_NOT_ATTACHED_OR_RECORDED_PATH_STALE"
            )
            reclaimable = None

        elif raw_root_mounted and not source_exists:
            source_reason = (
                "RAW_SOURCE_NOT_FOUND_IN_ATTACHED_INPUT"
            )
            reclaimable = False

        elif (
            fmt_current == "SET"
            and current_source is not None
        ):
            sidecar = sidecar_for_set(
                current_source
            )

            source_sidecar_exists = sidecar.is_file()

            fdt = Path(current_source).with_suffix(
                ".fdt"
            )

            source_fdt_exists = fdt.is_file()

            # V8 requires the channels.tsv sidecar.
            # The external .fdt is recorded when present, but is not assumed
            # mandatory for every possible EEGLAB storage layout.
            reclaimable = bool(
                source_sidecar_exists
            )

            source_reason = (
                "SET_SOURCE_AND_CHANNELS_TSV_FOUND"
                if reclaimable
                else "SET_CHANNELS_TSV_MISSING"
            )

        elif (
            fmt_current == "MAT"
            and current_source is not None
        ):
            reclaimable = True
            source_reason = "MAT_SOURCE_FILE_FOUND"

        else:
            source_reason = (
                "SOURCE_FORMAT_OR_PATH_UNRESOLVED"
            )
            reclaimable = None

        packs_for_pid = pack_pid_map.get(
            pid,
            []
        )

        has_pack = len(packs_for_pid) == 1
        duplicate_pack = len(packs_for_pid) > 1

        pack_name = (
            packs_for_pid[0]
            if has_pack
            else "|".join(packs_for_pid)
        )

        file_set = (
            pack_file_map.get(
                (pack_name, pid),
                set()
            )
            if has_pack
            else set()
        )

        manifest_status = status_row.get(
            "status",
            ""
        )

        if (
            pd.isna(manifest_status)
            or str(manifest_status).strip().lower()
            in {"", "nan", "none"}
        ):
            manifest_status = roster_row.get(
                "preprocessing_status",
                "NOT_STARTED"
            )

        error_value = status_row.get(
            "error",
            ""
        )

        if (
            pd.isna(error_value)
            or str(error_value).strip().lower()
            in {"", "nan", "none"}
        ):
            error_value = roster_row.get(
                "processing_error",
                ""
            )

        if (
            pd.isna(error_value)
            or str(error_value).strip().lower()
            in {"", "nan", "none"}
        ):
            error_value = log_row.get(
                "error",
                ""
            )

        rec = {
            "participant_id": pid,
            "diagnosis": diagnosis,
            "format": fmt_current or fmt,
            "inventory_format": fmt,
            "processing_status": str(manifest_status),
            "processing_error": str(error_value or ""),
            "has_valid_pack": False,
            "pack_name": pack_name,
            "pack_duplicate": duplicate_pack,
            "source_exists": source_exists,
            "source_sidecar_exists": source_sidecar_exists,
            "source_fdt_exists": source_fdt_exists,
            "source_reclaimable_by_v8": reclaimable,
            "source_assessment": source_reason,
            "raw_source_path": (
                str(current_source)
                if current_source
                else raw_path
            ),
            "audit_issues": "",
            "audit_warnings": "",
        }

        if duplicate_pack:
            rec["audit_issues"] = (
                "PARTICIPANT_APPEARS_IN_MULTIPLE_PACKS"
            )

        elif has_pack:
            pack_problem = next(
                (
                    x for x in pack_records
                    if (
                        x["pack_name"] == pack_name
                        and x["pack_status"] != "OK"
                    )
                ),
                None
            )

            if pack_problem:
                rec["audit_issues"] = (
                    "PACK_LEVEL_INTEGRITY_ERROR:"
                    + pack_problem["errors"]
                )

            else:
                try:
                    pack_path = chunk_dir / pack_name

                    raw_handle, zf = open_hbnpack(
                        pack_path
                    )

                    audit_status_row = (
                        dict(status_row)
                        if status_row
                        else {}
                    )

                    if (
                        not audit_status_row.get("status")
                        or pd.isna(
                            audit_status_row.get("status")
                        )
                    ):
                        audit_status_row["status"] = (
                            manifest_status
                        )

                    if (
                        not audit_status_row.get(
                            "processing_version"
                        )
                        or pd.isna(
                            audit_status_row.get(
                                "processing_version"
                            )
                        )
                    ):
                        audit_status_row[
                            "processing_version"
                        ] = roster_row.get(
                            "processing_version",
                            PROCESSING_VERSION
                        )

                    if (
                        not audit_status_row.get("error")
                        or pd.isna(
                            audit_status_row.get("error")
                        )
                    ):
                        audit_status_row["error"] = (
                            error_value
                        )

                    try:
                        checked = audit_npz_and_qc(
                            zf,
                            pid,
                            diagnosis,
                            fmt_current or fmt,
                            audit_status_row,
                            file_set
                        )

                    finally:
                        zf.close()
                        raw_handle.close()

                    for key, value in checked.items():
                        if key not in {
                            "participant_id",
                            "diagnosis",
                            "format"
                        }:
                            rec[key] = value

                    rec["has_valid_pack"] = bool(
                        checked.get(
                            "artifact_checks_ok",
                            False
                        )
                        and len(
                            set(REQUIRED_OUTPUTS) - set(file_set)
                        ) == 0
                        and str(manifest_status)
                        in TERMINAL_STATUSES
                    )

                except Exception as exc:
                    rec["audit_issues"] = (
                        f"PARTICIPANT_AUDIT_EXCEPTION:"
                        f"{type(exc).__name__}:{exc}"
                    )

        # Explain every participant without a valid published pack.
        status = str(
            rec.get(
                "processing_status",
                "NOT_STARTED"
            )
        )

        if not rec["has_valid_pack"]:

            if duplicate_pack:
                missing_reason = (
                    "DUPLICATE_PACK_MEMBERSHIP_REQUIRES_MANUAL_REVIEW"
                )

            elif has_pack:
                missing_reason = (
                    "PACK_PRESENT_BUT_ARTIFACT_OR_STATUS_AUDIT_FAILED"
                )

            elif status == "FAILED_RETRYABLE":
                missing_reason = (
                    "FAILED_RETRYABLE: "
                    + str(
                        rec.get(
                            "processing_error",
                            "No recorded error"
                        )
                    )
                )

            elif status == "PROCESSING":
                missing_reason = (
                    "INTERRUPTED_OR_STALE_PROCESSING_STATUS"
                )

            elif status in TERMINAL_STATUSES:
                missing_reason = (
                    "TERMINAL_STATUS_BUT_NO_PACK_IN_LATEST_DATASET"
                )

            else:
                missing_reason = (
                    "NO_PUBLISHED_PACK_AND_NO_TERMINAL_STATUS"
                )

            rec["missing_or_review_reason"] = missing_reason

            if reclaimable is True:
                rec["recovery_assessment"] = (
                    "RAW_SOURCE_AVAILABLE_RETRY_OR_REPACK_CANDIDATE"
                )

            elif reclaimable is False:
                rec["recovery_assessment"] = (
                    "RAW_SOURCE_MISSING_OR_INVALID_UNDER_V8_INVENTORY_RULES"
                )

            else:
                rec["recovery_assessment"] = (
                    "CANNOT_ASSESS_UNTIL_RAW_INPUT_IS_ATTACHED"
                )

        else:
            rec["missing_or_review_reason"] = ""
            rec["recovery_assessment"] = (
                "ALREADY_PACKED_AND_STRUCTURALLY_VALID"
            )

        participant_records.append(rec)

        if idx % 25 == 0 or idx == len(cohort):
            say(
                f"Participant audit: {idx}/{len(cohort)}"
            )


    participants = pd.DataFrame(
        participant_records
    )


    # ---------------- OPTIONAL RAW SOURCE HASH VERIFICATION ---------------

    if VERIFY_RAW_SOURCE_HASHES and raw_root_mounted:

        say(
            "\nVerifying raw source SHA256 values against qc.json."
        )

        source_hash_results = []

        for _, participant in participants.iterrows():

            pid = participant["participant_id"]
            pack_name = participant["pack_name"]
            source_path = participant["raw_source_path"]

            if (
                not pack_name
                or "|" in str(pack_name)
                or not source_path
                or not Path(source_path).is_file()
            ):
                continue

            try:
                raw_handle, zf = open_hbnpack(
                    chunk_dir / pack_name
                )

                try:
                    qc = read_pack_member_json(
                        zf,
                        pid,
                        "qc.json"
                    )
                finally:
                    zf.close()
                    raw_handle.close()

                source = Path(source_path)

                observed_hash = sha256_path(source)

                source_hash_ok = (
                    observed_hash.lower()
                    == str(
                        qc.get("source_sha256", "")
                    ).lower()
                )

                fdt_expected = str(
                    qc.get("fdt_sha256", "") or ""
                )

                fdt_hash_ok = True

                if fdt_expected:
                    fdt_file = source.with_suffix(".fdt")

                    fdt_hash_ok = (
                        fdt_file.is_file()
                        and sha256_path(fdt_file).lower()
                        == fdt_expected.lower()
                    )

                source_hash_results.append({
                    "participant_id": pid,
                    "raw_source_sha256_ok": source_hash_ok,
                    "fdt_sha256_ok": fdt_hash_ok,
                })

            except Exception as exc:
                source_hash_results.append({
                    "participant_id": pid,
                    "raw_source_sha256_ok": False,
                    "fdt_sha256_ok": False,
                    "error": (
                        f"{type(exc).__name__}: {exc}"
                    ),
                })

        if source_hash_results:
            hash_df = pd.DataFrame(
                source_hash_results
            )

            participants = participants.merge(
                hash_df,
                on="participant_id",
                how="left"
            )


    # ---------------------------- CROSS-CHECKS ------------------------------

    report_feature_ids = set(feature_rows)
    report_qc_ids = set(qc_rows)

    valid_pack_ids = set(
        participants.loc[
            participants["has_valid_pack"] == True,
            "participant_id"
        ]
    )

    feature_missing_ids = sorted(
        valid_pack_ids - report_feature_ids
    )

    feature_orphan_ids = sorted(
        report_feature_ids - published_ids
    )

    qc_missing_ids = sorted(
        valid_pack_ids - report_qc_ids
    )

    # Diagnosis-by-format table. This is important because format and
    # diagnosis may be confounded in the cohort.
    format_table = participants.pivot_table(
        index="format",
        columns="diagnosis",
        values="participant_id",
        aggfunc="count",
        fill_value=0
    )

    status_counts = (
        participants["processing_status"]
        .fillna("NA")
        .value_counts()
        .to_dict()
    )

    missing_df = participants[
        participants["has_valid_pack"] != True
    ].copy()

    invalid_packed_df = participants[
        participants["pack_name"].astype(str).ne("")
        & (
            participants["has_valid_pack"] != True
        )
    ].copy()

    valid_df = participants[
        participants["has_valid_pack"] == True
    ].copy()

    if not valid_df.empty:
        valid_df["training_candidate_set"] = (
            valid_df["training_candidate_set"].map(safe_bool)
        )

        valid_df[
            "training_candidate_mat_exploratory"
        ] = (
            valid_df[
                "training_candidate_mat_exploratory"
            ].map(safe_bool)
        )


    # ------------------------------ SUMMARY --------------------------------

    summary = {
        "dataset_root": str(OUTPUT_ROOT),

        "processing_version_in_config": (
            config.get("processing_version")
        ),

        "expected_cohort_n": EXPECTED_N,
        "observed_cohort_n": int(len(cohort)),

        "observed_unique_cohort_ids": int(
            cohort["participant_id"].nunique()
        ),

        "duplicate_cohort_ids_detected": (
            duplicate_cohort_ids
        ),

        "diagnosis_counts": {
            str(k): int(v)
            for k, v in diag_counts.items()
        },

        "expected_diagnosis_counts": (
            EXPECTED_DIAGNOSIS
        ),

        "explicit_exclusion_manifest_ids": (
            excluded_ids_found
        ),

        "explicit_exclusion_manifest_matches_expected": (
            bool(excluded_manifest_ok)
        ),

        "excluded_ids_unexpectedly_in_cohort": (
            cohort_exclusion_overlap
        ),

        "raw_inventory_format_counts": (
            inventory_format_counts
        ),

        "raw_inventory_ids_missing_from_manifest": (
            inventory_id_missing
        ),

        "raw_inventory_ids_outside_manifest": (
            inventory_id_extra
        ),

        "pack_count": int(len(pack_paths)),

        "unique_packed_participant_ids": int(
            len(published_ids)
        ),

        "valid_packed_participants": int(
            len(valid_df)
        ),

        "cohort_ids_missing_or_invalid": int(
            len(missing_df)
        ),

        "invalid_participants_with_pack": int(
            len(invalid_packed_df)
        ),

        "duplicate_pack_participant_ids": int(
            len(pack_dup_ids)
        ),

        "orphan_packed_ids_not_in_cohort": int(
            len(orphan_packed_ids)
        ),

        "required_pack_member_hashes_checked": int(
            n_manifest_files
        ),

        "member_sha256_ok": int(n_hash_ok),
        "member_sha256_bad": int(n_hash_bad),
        "member_sha256_missing": int(n_hash_missing),

        "status_counts": {
            str(k): int(v)
            for k, v in status_counts.items()
        },

        "valid_SET_participants": int(
            (valid_df["format"] == "SET").sum()
        ) if not valid_df.empty else 0,

        "valid_MAT_participants": int(
            (valid_df["format"] == "MAT").sum()
        ) if not valid_df.empty else 0,

        "SET_training_candidates_strict": int(
            valid_df[
                "training_candidate_set"
            ].map(safe_bool).sum()
        ) if not valid_df.empty else 0,

        "MAT_training_candidates_exploratory_only": int(
            valid_df[
                "training_candidate_mat_exploratory"
            ].map(safe_bool).sum()
        ) if not valid_df.empty else 0,

        "raw_input_root_mounted": bool(
            raw_root_mounted
        ),

        "raw_source_scan_format_counts": {
            "SET": int(
                sum(
                    len(v["SET"])
                    for v in raw_found.values()
                )
            ),
            "MAT": int(
                sum(
                    len(v["MAT"])
                    for v in raw_found.values()
                )
            ),
        },

        "feature_report_missing_for_valid_pack_ids": (
            feature_missing_ids
        ),

        "qc_report_missing_for_valid_pack_ids": (
            qc_missing_ids
        ),

        "feature_report_orphan_ids_not_in_any_pack": (
            feature_orphan_ids
        ),

        "pack_level_errors": global_pack_errors,
    }


    # ------------------------------ SAVE -----------------------------------

    participants.to_csv(
        AUDIT_DIR / "participant_audit_592.csv",
        index=False
    )

    missing_df.to_csv(
        AUDIT_DIR / "missing_or_review_participants.csv",
        index=False
    )

    invalid_packed_df.to_csv(
        AUDIT_DIR / "packed_but_invalid_participants.csv",
        index=False
    )

    pd.DataFrame(pack_records).to_csv(
        AUDIT_DIR / "pack_integrity_audit.csv",
        index=False
    )

    pd.DataFrame(
        [{"participant_id": x} for x in orphan_packed_ids]
    ).to_csv(
        AUDIT_DIR / "orphan_packed_ids.csv",
        index=False
    )

    format_table.to_csv(
        AUDIT_DIR / "diagnosis_by_format.csv"
    )

    (
        AUDIT_DIR / "summary.json"
    ).write_text(
        json.dumps(
            summary,
            indent=2,
            default=str
        )
    )
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path)
    parser.add_argument("--raw-root", required=True, type=Path)
    parser.add_argument("--exclusions", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify-raw-hashes", action="store_true")
    options = parser.parse_args(argv)
    try:
        run_audit(**vars(options))
    except Exception as exc:
        parser.exit(1, f"EEG audit stopped ({type(exc).__name__}); inspect the approved private inputs/output.\n")
    print("EEG audit reports created in the approved output directory.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
