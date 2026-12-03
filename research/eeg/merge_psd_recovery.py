"""Stage and verify the original local PSD-only HBNPACK merge; never upload it."""

import argparse
import copy
import hashlib
import json
import os
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from .recover_from_audit import PARTICIPANT_ID, require_private_output
else:
    from recover_from_audit import PARTICIPANT_ID, require_private_output

PACK_MAGIC = b"HBNPACK1\0"
EXPECTED_RECOVERED = 91

def sha256_file(path):
    digest = hashlib.sha256()

    with open(path, "rb") as f:
        for block in iter(
            lambda: f.read(8 * 1024 * 1024),
            b""
        ):
            digest.update(block)

    return digest.hexdigest()


def sha256_zip_member(zf, member_name):
    digest = hashlib.sha256()

    with zf.open(member_name, "r") as f:
        for block in iter(
            lambda: f.read(8 * 1024 * 1024),
            b""
        ):
            digest.update(block)

    return digest.hexdigest()


def open_hbnpack(path):
    """
    HBNPACK format:
        b'HBNPACK1\\0' + ZIP archive
    """
    raw = open(path, "rb")

    magic = raw.read(len(PACK_MAGIC))

    if magic != PACK_MAGIC:
        raw.close()
        raise RuntimeError(
            f"Invalid HBNPACK magic header: {path}"
        )

    raw.seek(len(PACK_MAGIC))

    try:
        zf = zipfile.ZipFile(
            raw,
            mode="r",
            allowZip64=True
        )
    except Exception:
        raw.close()
        raise

    return raw, zf


def close_hbnpack(raw, zf):
    try:
        zf.close()
    finally:
        raw.close()


def read_pack_manifest(zf, pack):
    try:
        return json.loads(
            zf.read("__meta__/manifest.json").decode("utf-8")
        )
    except Exception as exc:
        raise RuntimeError(
            f"Cannot read HBNPACK manifest: {pack}\n{exc}"
        ) from exc

def restore_missing_files(source_root, target_root):

    copied = 0
    linked = 0
    preserved = 0

    for root, dirs, files in os.walk(source_root):

        dirs.sort()
        files.sort()

        root = Path(root)
        relative_root = root.relative_to(source_root)

        for filename in files:

            source = root / filename
            relative_path = relative_root / filename
            destination = target_root / relative_path

            destination.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            is_pack = (
                relative_path.parts
                and relative_path.parts[0] == "chunks"
                and filename.endswith(".hbnpack")
            )

            if destination.is_symlink() and not destination.exists():
                destination.unlink()

            if destination.exists():

                if is_pack:
                    raw, zf = open_hbnpack(destination)

                    try:
                        bad_member = zf.testzip()

                        if bad_member:
                            raise RuntimeError(
                                f"Existing local pack is corrupt: "
                                f"{destination}/{bad_member}"
                            )

                        read_pack_manifest(zf, destination)

                    finally:
                        close_hbnpack(raw, zf)

                preserved += 1
                continue

            if is_pack:

                # Unchanged packs stay read-only links to the mounted source.
                destination.symlink_to(
                    source.resolve(strict=True)
                )

                linked += 1

            else:
                shutil.copy2(source, destination)
                copied += 1

    print(
        "\nStage restoration complete:"
        f"\n  Existing files preserved: {preserved}"
        f"\n  Pack links created:       {linked}"
        f"\n  Other files copied:       {copied}"
    )


def merge_recovered_release(source_release, recovery_root, stage, dataset_handle, *, expected_recovered=EXPECTED_RECOVERED):
    """Rebuild affected packs in a new local stage without modifying originals."""
    OUTPUT_MOUNT = Path(source_release).resolve(strict=True)
    RECOVERY_ROOT = Path(recovery_root).resolve(strict=True)
    STAGE = require_private_output(stage, OUTPUT_MOUNT, RECOVERY_ROOT)
    OVERRIDES = RECOVERY_ROOT / "overrides"
    RECOVERY_REPORT = RECOVERY_ROOT / "reports" / "psd_recovery_results.csv"
    if not OUTPUT_MOUNT.is_dir() or not OVERRIDES.is_dir():
        raise FileNotFoundError("Original release or recovery overrides directory missing.")
    CHUNKS, REPORTS = STAGE / "chunks", STAGE / "reports"
    STAGE.mkdir(parents=True, exist_ok=False)
    for output in (CHUNKS, REPORTS):
        output.mkdir()
    restore_missing_files(OUTPUT_MOUNT, STAGE)


    # Verify the required structure exists.
    for required in [
        STAGE / "pipeline_config.json",
        CHUNKS,
        REPORTS,
    ]:
        if not required.exists():
            raise RuntimeError(
                f"Preprocessed dataset structure is incomplete: {required}"
            )


    # ================================================================
    # 5. DISCOVER AND VALIDATE RECOVERED PARTICIPANTS
    # ================================================================

    recovery = {}
    empty_array_notes = []

    candidate_dirs = sorted(
        p for p in OVERRIDES.iterdir()
        if p.is_dir() and PARTICIPANT_ID.fullmatch(p.name)
    )

    if not candidate_dirs:
        raise RuntimeError(
            f"No participant recovery folders found in {OVERRIDES}"
        )


    for participant_dir in candidate_dirs:

        pid = participant_dir.name.strip()

        psd_path = participant_dir / "psd.npz"
        features_path = participant_dir / "features.json"

        if not psd_path.is_file():
            raise RuntimeError(
                f"Missing recovered psd.npz for {pid}:\n{psd_path}"
            )

        if not features_path.is_file():
            raise RuntimeError(
                f"Missing recovered features.json for {pid}:\n"
                f"{features_path}"
            )

        # Validate JSON.
        try:
            feature_obj = json.loads(
                features_path.read_text(encoding="utf-8")
            )
        except Exception as exc:
            raise RuntimeError(
                f"Invalid features.json for {pid}: {exc}"
            ) from exc

        if not isinstance(feature_obj, dict):
            raise RuntimeError(
                f"features.json must contain a JSON object for {pid}"
            )

        if str(feature_obj.get("participant_id", "")).strip() != pid:
            raise RuntimeError(
                f"Participant ID mismatch in features.json for {pid}.\n"
                f"Found: {feature_obj.get('participant_id')!r}"
            )

        # Validate PSD archive readability.
        #
        # IMPORTANT:
        # Empty condition-specific arrays are permitted.
        # For example, EO_mean_psd may be empty when no valid EO
        # spectral estimate was available.
        #
        # Empty arrays are preserved exactly as they are.
        try:

            empty_keys = []

            with np.load(
                psd_path,
                allow_pickle=False
            ) as psd:

                if not psd.files:
                    raise RuntimeError(
                        f"PSD archive contains no arrays for {pid}"
                    )

                for key in psd.files:

                    array = psd[key]

                    # Empty arrays are NOT treated as corruption.
                    if array.size == 0:
                        empty_keys.append(key)

            if empty_keys:
                empty_array_notes.append({
                    "participant_id": pid,
                    "empty_arrays": empty_keys
                })

                print(
                    f"NOTE {pid}: retaining empty PSD arrays "
                    f"{empty_keys}"
                )

        except Exception as exc:
            raise RuntimeError(
                f"PSD archive cannot be read for {pid}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

        recovery[pid] = {
            "psd": psd_path,
            "features": features_path,
            "feature_obj": feature_obj,
        }


    if len(recovery) != expected_recovered:
        raise RuntimeError(
            f"Expected {expected_recovered} recovered participants, "
            f"but found {len(recovery)}.\n"
            "No HBNPACK files have been modified."
        )


    print("\nRECOVERY VALIDATION PASSED")
    print("Recovered participants:", len(recovery))
    print("Participants with empty PSD arrays:", len(empty_array_notes))


    # ================================================================
    # 6. INVENTORY ALL EXISTING PARTICIPANT PACKS
    # ================================================================

    packs = sorted(
        CHUNKS.glob("participants_*.hbnpack")
    )

    if not packs:
        raise RuntimeError(
            f"No participant packs found in {CHUNKS}"
        )


    pack_info = {}
    participant_to_pack = {}
    all_original_ids = set()


    for pack in packs:

        raw, zf = open_hbnpack(pack)

        try:

            bad_member = zf.testzip()

            if bad_member:
                raise RuntimeError(
                    f"ZIP CRC validation failed: "
                    f"{pack.name}/{bad_member}"
                )

            manifest = read_pack_manifest(zf, pack)

            ids = [
                str(x)
                for x in manifest.get("participant_ids", [])
            ]

            if not ids:
                raise RuntimeError(
                    f"No participant IDs in manifest: {pack.name}"
                )

            if len(ids) != len(set(ids)):
                raise RuntimeError(
                    f"Duplicate participant IDs within {pack.name}"
                )

            infos = zf.infolist()
            names = [info.filename for info in infos]

            if len(names) != len(set(names)):
                raise RuntimeError(
                    f"Duplicate ZIP member names in {pack.name}"
                )

            member_names = set(names)

            original_member_metadata = {
                info.filename: (
                    info.CRC,
                    info.file_size,
                    info.compress_type
                )
                for info in infos
            }

            for pid in ids:

                if pid in participant_to_pack:
                    raise RuntimeError(
                        f"Participant occurs in more than one pack: {pid}"
                    )

                participant_to_pack[pid] = pack
                all_original_ids.add(pid)

            pack_info[pack] = {
                "ids": ids,
                "members": member_names,
                "manifest": manifest,
                "member_metadata": original_member_metadata,
            }

        finally:
            close_hbnpack(raw, zf)


    missing_ids = sorted(
        set(recovery) - all_original_ids
    )

    if missing_ids:
        raise RuntimeError(
            "Recovered participants are missing from the existing "
            "preprocessed dataset:\n"
            + "\n".join(missing_ids)
            + "\nNo HBNPACK files have been modified."
        )


    # ================================================================
    # 7. BUILD EXACT REPLACEMENT MAP
    # ================================================================

    replacements_by_pack = {}

    for pid, files in recovery.items():

        pack = participant_to_pack[pid]

        psd_member = f"participants/{pid}/psd.npz"
        features_member = f"participants/{pid}/features.json"

        members = pack_info[pack]["members"]

        for member in [psd_member, features_member]:

            if member not in members:
                raise RuntimeError(
                    f"Expected member is missing from {pack.name}:\n"
                    f"{member}\n"
                    "No packs have been modified."
                )

        replacements_by_pack.setdefault(
            pack,
            {}
        )[psd_member] = files["psd"]

        replacements_by_pack[pack][features_member] = (
            files["features"]
        )


    print("\nPACK INVENTORY PASSED")
    print("Existing participant count:", len(all_original_ids))
    print("Recovered participant count:", len(recovery))
    print("Packs containing recovered participants:", len(replacements_by_pack))


    # ================================================================
    # 8. CHECK TEMPORARY DISK SPACE
    # ================================================================

    largest_affected_pack = max(
        pack.stat().st_size
        for pack in replacements_by_pack
    )

    free_bytes = shutil.disk_usage(STAGE).free

    required_bytes = (
        largest_affected_pack
        + 1024 * 1024 * 1024
    )

    if free_bytes < required_bytes:
        raise RuntimeError(
            "Insufficient temporary disk space for safe pack rewriting.\n"
            f"Free space: {free_bytes / 1024**3:.2f} GiB\n"
            f"Required:   {required_bytes / 1024**3:.2f} GiB\n"
            "No packs have been modified."
        )


    # ================================================================
    # STEP 9 — SAFE HBNPACK REWRITE
    # FIX: NEVER REUSE SOURCE ZipInfo OBJECTS FOR WRITING
    # ================================================================


    updated_pack_names = []
    updated_member_count = 0

    for pack in sorted(replacements_by_pack):

        print(f"\nUpdating pack: {pack.name}")

        replacements = replacements_by_pack[pack]

        original_ids = pack_info[pack]["ids"]
        original_members = pack_info[pack]["members"]
        original_manifest = pack_info[pack]["manifest"]

        tmp_pack = pack.with_name(
            pack.name + ".recovery.tmp"
        )

        # Remove only an incomplete temporary output from the failed run.
        tmp_pack.unlink(missing_ok=True)

        manifest_rows = original_manifest.get("files", [])

        rows_by_path = {
            str(row.get("relative_path")): dict(row)
            for row in manifest_rows
        }

        if len(rows_by_path) != len(manifest_rows):
            raise RuntimeError(
                f"Duplicate manifest paths in {pack.name}"
            )

        for member in replacements:
            if member not in rows_by_path:
                raise RuntimeError(
                    f"Manifest entry missing: {member}"
                )

        raw_in, src_zip = open_hbnpack(pack)

        try:

            manifest_infos = [
                info for info in src_zip.infolist()
                if info.filename == "__meta__/manifest.json"
            ]

            if len(manifest_infos) != 1:
                raise RuntimeError(
                    f"Invalid manifest entry count in {pack.name}"
                )

            manifest_info = manifest_infos[0]

            new_manifest = dict(original_manifest)

            with open(tmp_pack, "wb") as raw_out:

                raw_out.write(PACK_MAGIC)

                with zipfile.ZipFile(
                    raw_out,
                    mode="w",
                    allowZip64=True
                ) as dst_zip:

                    seen = set()

                    for source_info in src_zip.infolist():

                        name = source_info.filename

                        if name == "__meta__/manifest.json":
                            continue

                        if name in seen:
                            raise RuntimeError(
                                f"Duplicate member {name} in {pack.name}"
                            )

                        seen.add(name)

                        # CRITICAL FIX:
                        # Copy ZipInfo before passing it to destination ZIP.
                        # The destination writer changes header_offset.
                        output_info = copy.copy(source_info)

                        if source_info.is_dir():

                            dst_zip.writestr(
                                output_info,
                                b""
                            )

                            continue

                        if name in replacements:

                            source_file = replacements[name]

                            with open(source_file, "rb") as input_file:

                                with dst_zip.open(
                                    output_info,
                                    "w",
                                    force_zip64=True
                                ) as output_file:

                                    shutil.copyfileobj(
                                        input_file,
                                        output_file,
                                        length=8 * 1024 * 1024
                                    )

                            row = rows_by_path[name]

                            row["size_bytes"] = (
                                source_file.stat().st_size
                            )

                            row["sha256"] = sha256_file(
                                source_file
                            )

                        else:

                            # Read with the untouched source ZipInfo.
                            # Write with its independent copy.
                            with src_zip.open(
                                source_info,
                                "r"
                            ) as input_file:

                                with dst_zip.open(
                                    output_info,
                                    "w",
                                    force_zip64=True
                                ) as output_file:

                                    shutil.copyfileobj(
                                        input_file,
                                        output_file,
                                        length=8 * 1024 * 1024
                                    )

                    expected_names = (
                        original_members
                        - {"__meta__/manifest.json"}
                    )

                    if seen != expected_names:
                        raise RuntimeError(
                            f"Member inventory changed in {pack.name}"
                        )

                    new_manifest["files"] = [
                        rows_by_path[str(row["relative_path"])]
                        for row in manifest_rows
                    ]

                    # Also clone manifest metadata before writing.
                    dst_zip.writestr(
                        copy.copy(manifest_info),
                        json.dumps(
                            new_manifest,
                            indent=2
                        ).encode("utf-8")
                    )

        finally:
            close_hbnpack(raw_in, src_zip)

        # ------------------------------------------------------------
        # VERIFY TEMPORARY PACK BEFORE REPLACING ORIGINAL
        # ------------------------------------------------------------

        raw_check, check_zip = open_hbnpack(tmp_pack)

        try:

            bad_member = check_zip.testzip()

            if bad_member:
                raise RuntimeError(
                    f"CRC failure: {pack.name}/{bad_member}"
                )

            check_manifest = read_pack_manifest(
                check_zip,
                tmp_pack
            )

            if set(check_zip.namelist()) != original_members:
                raise RuntimeError(
                    f"ZIP inventory changed: {pack.name}"
                )

            for member in check_zip.infolist():
                if member.filename not in replacements and member.filename != "__meta__/manifest.json":
                    prior = pack_info[pack]["member_metadata"][member.filename]
                    if (member.CRC, member.file_size, member.compress_type) != prior:
                        raise RuntimeError(f"Untouched member metadata changed: {member.filename}")

            if check_manifest["participant_ids"] != original_ids:
                raise RuntimeError(
                    f"Participant IDs changed: {pack.name}"
                )

            manifest_index = {
                row["relative_path"]: row
                for row in check_manifest["files"]
            }

            for member, source_file in replacements.items():

                actual_hash = sha256_zip_member(
                    check_zip,
                    member
                )

                expected_hash = sha256_file(source_file)

                if actual_hash != expected_hash:
                    raise RuntimeError(
                        f"Recovered payload hash mismatch: {member}"
                    )

                row = manifest_index.get(member)

                if row is None:
                    raise RuntimeError(
                        f"Manifest entry missing: {member}"
                    )

                if row["sha256"] != actual_hash:
                    raise RuntimeError(
                        f"Manifest hash mismatch: {member}"
                    )

                if int(row["size_bytes"]) != source_file.stat().st_size:
                    raise RuntimeError(
                        f"Manifest size mismatch: {member}"
                    )

        finally:
            close_hbnpack(raw_check, check_zip)

        # Replace original only after complete validation.
        os.replace(tmp_pack, pack)

        updated_pack_names.append(pack.name)
        updated_member_count += len(replacements)

        print(
            f"SUCCESS: {pack.name} — "
            f"{len(replacements)} recovered files applied and verified."
        )

    print("\nALL AFFECTED PACKS SUCCESSFULLY UPDATED.")
    print("Packs updated:", len(updated_pack_names))
    print("Recovered files replaced:", updated_member_count)

    # ================================================================
    # 10. UPDATE COMBINED PARTICIPANT FEATURES CSV
    # ================================================================

    features_csv = (
        REPORTS
        / "participant_features.csv"
    )

    if not features_csv.is_file():
        raise FileNotFoundError(
            f"Feature report not found: {features_csv}"
        )

    features_df = pd.read_csv(
        features_csv,
        low_memory=False
    )

    if "participant_id" not in features_df.columns:
        raise RuntimeError(
            "participant_features.csv has no participant_id column."
        )

    features_df["participant_id"] = (
        features_df["participant_id"].astype(str)
    )

    if features_df["participant_id"].duplicated().any():
        duplicates = features_df.loc[
            features_df["participant_id"].duplicated(),
            "participant_id"
        ].tolist()

        raise RuntimeError(
            f"Duplicate participant IDs in feature CSV: {duplicates[:20]}"
        )

    features_df = features_df.set_index("participant_id")

    # Update only feature fields supplied by the recovered JSON.
    # No existing participant row is removed.
    new_columns = dict.fromkeys(
        key for item in recovery.values() for key in item["feature_obj"]
        if key != "participant_id" and key not in features_df.columns
    )
    if new_columns:
        features_df = pd.concat([
            features_df, pd.DataFrame(pd.NA, index=features_df.index, columns=list(new_columns), dtype=object)
        ], axis=1)

    for pid, item in recovery.items():

        obj = item["feature_obj"]

        if pid not in features_df.index:
            features_df.loc[pid] = pd.NA

        for column, value in obj.items():

            if column == "participant_id":
                continue

            features_df[column] = features_df[column].astype(object)

            features_df.at[pid, column] = value


    features_df.index.name = "participant_id"

    features_tmp = (
        REPORTS
        / "participant_features.csv.tmp"
    )

    features_df.reset_index().to_csv(
        features_tmp,
        index=False
    )

    os.replace(
        features_tmp,
        features_csv
    )

    print("\nUpdated participant_features.csv")
    print("Feature rows retained/updated:", len(features_df))


    # ================================================================
    # 11. SAVE RECOVERY AUDIT REPORTS
    # ================================================================

    if RECOVERY_REPORT.is_file():

        shutil.copy2(
            RECOVERY_REPORT,
            REPORTS / "psd_recovery_results.csv"
        )


    recovered_rows = []

    for pid, item in recovery.items():

        obj = item["feature_obj"]

        recovered_rows.append({
            "participant_id": pid,
            "format": obj.get(
                "format",
                obj.get("data_format", obj.get("recording_format", "UNKNOWN"))
            ),
            "psd_file": "psd.npz",
            "features_file": "features.json",
            "empty_psd_arrays": ";".join(
                next(
                    (
                        x["empty_arrays"]
                        for x in empty_array_notes
                        if x["participant_id"] == pid
                    ),
                    []
                )
            )
        })


    recovered_list_path = (
        REPORTS
        / "recovered_psd_participants.csv"
    )

    pd.DataFrame(recovered_rows).to_csv(
        recovered_list_path,
        index=False
    )


    format_counts = (
        pd.DataFrame(recovered_rows)["format"]
        .value_counts(dropna=False)
        .to_dict()
    )


    summary = {
        "operation": "recovered_psd_merge",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_handle": dataset_handle,
        "recovered_participant_count": len(recovery),
        "recovered_participant_ids": sorted(recovery),
        "recovered_format_counts": {
            str(k): int(v)
            for k, v in format_counts.items()
        },
        "original_packed_participant_count": len(all_original_ids),
        "participant_count_after_update": len(all_original_ids),
        "participant_ids_removed": [],
        "participant_ids_excluded": [],
        "updated_packs": updated_pack_names,
        "updated_pack_count": len(updated_pack_names),
        "updated_member_count": updated_member_count,
        "replaced_files_per_recovered_participant": [
            "psd.npz",
            "features.json"
        ],
        "cleaned_epochs_modified": False,
        "raw_recordings_modified": False,
        "README_update": "deferred",
        "empty_psd_arrays_allowed": True,
        "participants_with_empty_psd_arrays": empty_array_notes
    }


    summary_tmp = (
        REPORTS
        / "psd_recovery_merge_summary.json.tmp"
    )

    summary_tmp.write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8"
    )

    os.replace(
        summary_tmp,
        REPORTS / "psd_recovery_merge_summary.json"
    )


    # ================================================================
    # 12. FINAL PACK INTEGRITY AND PARTICIPANT INVENTORY
    # ================================================================

    final_ids = set()
    final_id_to_pack = {}

    for pack in sorted(CHUNKS.glob("participants_*.hbnpack")):

        raw, zf = open_hbnpack(pack)

        try:

            bad_member = zf.testzip()

            if bad_member:
                raise RuntimeError(
                    f"Final CRC verification failed: "
                    f"{pack.name}/{bad_member}"
                )

            manifest = read_pack_manifest(zf, pack)

            ids = [
                str(x)
                for x in manifest.get("participant_ids", [])
            ]

            if len(ids) != len(set(ids)):
                raise RuntimeError(
                    f"Duplicate participant IDs in {pack.name}"
                )

            if ids != pack_info[pack]["ids"]:
                raise RuntimeError(
                    f"Participant inventory changed in {pack.name}"
                )

            for pid in ids:

                if pid in final_id_to_pack:
                    raise RuntimeError(
                        f"Duplicate participant across packs: {pid}"
                    )

                final_id_to_pack[pid] = pack
                final_ids.add(pid)

            # Verify both recovered output members for each participant in the packs.
            for pid in recovery:

                if final_id_to_pack.get(pid) != pack:
                    continue

                for filename in ["psd.npz", "features.json"]:

                    member = f"participants/{pid}/{filename}"

                    if member not in zf.namelist():
                        raise RuntimeError(
                            f"Missing recovered member: {member}"
                        )

                    row = next(
                        (
                            r for r in manifest.get("files", [])
                            if r.get("relative_path") == member
                        ),
                        None
                    )

                    if row is None:
                        raise RuntimeError(
                            f"Missing manifest entry for {member}"
                        )

                    actual_hash = sha256_zip_member(zf, member)

                    if actual_hash != row.get("sha256"):
                        raise RuntimeError(
                            f"Final SHA256 verification failed: {member}"
                        )

        finally:
            close_hbnpack(raw, zf)


    if final_ids != all_original_ids:
        raise RuntimeError(
            "Final participant inventory differs from the original inventory.\n"
            f"Original participants: {len(all_original_ids)}\n"
            f"Final participants: {len(final_ids)}\n"
            "Local staging failed."
        )

    if not set(recovery).issubset(final_ids):
        raise RuntimeError(
            "Some recovered participants are missing from final packs. "
            "Local staging failed."
        )

    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-release", required=True, type=Path)
    parser.add_argument("--recovery-root", required=True, type=Path)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--dataset-handle", required=True, help="Original release identifier, for the audit report only.")
    args = parser.parse_args()
    merge_recovered_release(args.source_release, args.recovery_root, args.stage, args.dataset_handle)


if __name__ == "__main__":
    main()
