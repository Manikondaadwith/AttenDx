"""Authorized MRI acquisition selection and DeepMRIPrep 0.3.0 GPU preprocessing.

The notebook logic is kept in its original sequence; restricted files and roots
are supplied by the operator. Logs and outputs remain in the private work root.
"""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import os
import sys


def pipeline(DATASET_ROOT, COHORT_CSV, QC_TSV, OUT):
    # The notebook's initial cells constructed this restricted cohort CSV.
    # Consume the existing authoritative file instead of redistributing it.
    import pandas as pd
    cohort = pd.read_csv(COHORT_CSV, dtype=str)
    assert len(cohort) == 592 and cohort["participant_id"].nunique() == 592

    def display(*args):
        # Existing audit tables go to the private local log, not stdout.
        for item in args:
            print(item)

    # Origin: preprocessing notebook cell 8 (zero-based).
    import pandas as pd
    import json
    import re
    from pathlib import Path
    from collections import Counter

    # ------------------------------------------------
    # 1. Rebuild MRI inventory for the 592 cohort
    # ------------------------------------------------


    cohort_ids = set(cohort["participant_id"].astype(str).str.strip())

    participant_roots = [
        DATASET_ROOT / "participants",
        DATASET_ROOT / "participants_additions"
    ]

    mri_rows = []

    for root in participant_roots:
        if not root.exists():
            continue

        for path in root.rglob("*"):
            if not path.is_file():
                continue

            if not (
                path.name.endswith(".nii") or
                path.name.endswith(".nii.gz")
            ):
                continue

            if "T1w" not in path.name:
                continue

            match = re.search(
                r"sub-(NDAR[A-Za-z0-9]+)", str(path)
            )

            if not match:
                continue

            sid = match.group(1)

            if sid not in cohort_ids:
                continue

            # Locate corresponding JSON sidecar
            if path.name.endswith(".nii.gz"):
                stem = path.name[:-7]
            else:
                stem = path.name[:-4]

            json_path = path.with_name(stem + ".json")

            # Extract acquisition information
            acq_match = re.search(r"acq-([^_]+)", path.name)
            acquisition = (
                acq_match.group(1) if acq_match else "Unspecified"
            )

            run_match = re.search(r"run-([^_]+)", path.name)
            run = run_match.group(1) if run_match else "None"

            # Read JSON metadata
            metadata = {}

            if json_path.exists():
                try:
                    with open(json_path, "r") as f:
                        metadata = json.load(f)
                except Exception:
                    pass

            mri_rows.append({
                "participant_id": sid,
                "acquisition": acquisition,
                "run": run,
                "filename": path.name,
                "path": str(path),
                "json_exists": json_path.exists(),
                "json_path": str(json_path),
                "Manufacturer": metadata.get("Manufacturer"),
                "ManufacturersModelName": metadata.get(
                    "ManufacturersModelName"
                ),
                "MagneticFieldStrength": metadata.get(
                    "MagneticFieldStrength"
                ),
                "MRAcquisitionType": metadata.get(
                    "MRAcquisitionType"
                ),
                "ScanningSequence": metadata.get(
                    "ScanningSequence"
                ),
                "SequenceVariant": metadata.get(
                    "SequenceVariant"
                ),
                "RepetitionTime": metadata.get("RepetitionTime"),
                "EchoTime": metadata.get("EchoTime"),
                "FlipAngle": metadata.get("FlipAngle"),
                "ReceiveCoilName": metadata.get("ReceiveCoilName"),
                "SliceThickness": metadata.get("SliceThickness"),
                "ImageType": str(metadata.get("ImageType"))
            })

    mri_df = pd.DataFrame(mri_rows)

    print("========== MRI INVENTORY ==========")
    print("Total scans:", len(mri_df))
    print("Unique participants:", mri_df["participant_id"].nunique())

    print("\nJSON sidecars found:", mri_df["json_exists"].sum())
    print("JSON sidecars missing:", (~mri_df["json_exists"]).sum())


    # ------------------------------------------------
    # 2. Inspect acquisition metadata
    # ------------------------------------------------

    print("\n========== ACQUISITION SUMMARY ==========")

    print(
        mri_df.groupby("acquisition")
        .agg(
            scans=("filename", "count"),
            participants=("participant_id", "nunique"),
            json_available=("json_exists", "sum")
        )
    )

    metadata_columns = [
        "Manufacturer",
        "ManufacturersModelName",
        "MagneticFieldStrength",
        "MRAcquisitionType",
        "ScanningSequence",
        "SequenceVariant",
        "RepetitionTime",
        "EchoTime",
        "FlipAngle",
        "ReceiveCoilName",
        "SliceThickness"
    ]

    print("\n========== JSON METADATA DISTRIBUTION ==========")

    for col in metadata_columns:
        if col in mri_df.columns:
            print("\n", col)
            print(mri_df[col].value_counts(dropna=False).head(8))


    # ------------------------------------------------
    # 3. Identify participants with multiple scans
    # ------------------------------------------------

    scan_counts = mri_df.groupby("participant_id").size()

    duplicate_ids = scan_counts[scan_counts > 1].index

    duplicate_df = mri_df[
        mri_df["participant_id"].isin(duplicate_ids)
    ].copy()

    print("\n========== MULTIPLE ACQUISITIONS ==========")
    print("Participants with multiple scans:", len(duplicate_ids))
    print("MRI files among these participants:", len(duplicate_df))

    display(
        duplicate_df[
            [
                "participant_id",
                "acquisition",
                "run",
                "Manufacturer",
                "MagneticFieldStrength",
                "MRAcquisitionType",
                "RepetitionTime",
                "EchoTime",
                "FlipAngle",
                "json_exists",
                "filename"
            ]
        ].sort_values(["participant_id", "acquisition"])
    )


    # ------------------------------------------------
    # 4. Inspect HBN original MRI QC reference
    # ------------------------------------------------

    qc_path = QC_TSV

    print("\n========== HBN MRI QC REFERENCE ==========")

    if qc_path.exists():

        qc_df = pd.read_csv(qc_path, sep="\t", dtype=str)

        print("QC shape:", qc_df.shape)
        print("QC columns:", qc_df.columns.tolist())

        print("\nFirst 5 QC rows:")
        print(qc_df.head().to_string(index=False))

        # Detect possible participant ID columns
        for col in qc_df.columns:
            matching = qc_df[col].astype(str).str.extract(
                r"(NDAR[A-Za-z0-9]+)", expand=False
            )

            matched_ids = set(matching.dropna()) & cohort_ids

            if len(matched_ids) > 0:
                print(
                    "\nPossible ID column:", col,
                    "| Target participants matched:", len(matched_ids)
                )

    else:
        print("Original T1 QC table not found at:", qc_path)


    # ------------------------------------------------
    # 5. Save MRI inventory for later use
    # ------------------------------------------------

    output_dir = OUT
    output_dir.mkdir(parents=True, exist_ok=True)

    inventory_path = output_dir / "mri_inventory_592.csv"

    mri_df.to_csv(inventory_path, index=False)

    print("\nInventory saved:", inventory_path)


    # Origin: preprocessing notebook cell 9 (zero-based).
    import pandas as pd
    from pathlib import Path


    # Load files
    cohort = pd.read_csv(
        COHORT_CSV,
        dtype=str
    )

    mri_df = pd.read_csv(
        OUT / "mri_inventory_592.csv",
        dtype={"participant_id": str}
    )

    qc_df = pd.read_csv(
        QC_TSV,
        sep="\t"
    )

    # Normalize participant IDs
    for df in [cohort, mri_df, qc_df]:
        df["participant_id"] = (
            df["participant_id"]
            .astype(str)
            .str.replace("sub-", "", regex=False)
            .str.strip()
        )

    # Derive MRI session from file path
    def get_session(path):
        parts = Path(path).parts

        for part in parts:
            if part.startswith("ses-"):
                return part.replace("ses-", "", 1)

        return None

    mri_df["session_id"] = mri_df["path"].apply(get_session)

    # Normalize QC session
    qc_df["session_id"] = (
        qc_df["session_id"]
        .astype(str)
        .str.replace("ses-", "", regex=False)
        .str.strip()
    )

    # ------------------------------------------------
    # 1. Check duplicate QC keys
    # ------------------------------------------------

    keys = ["participant_id", "session_id"]

    duplicate_qc = qc_df[
        qc_df.duplicated(keys, keep=False)
    ].sort_values(keys)

    print("========== QC DUPLICATE CHECK ==========")
    print("Total QC records:", len(qc_df))
    print("Unique participant-session pairs:",
          qc_df.drop_duplicates(keys).shape[0])
    print("Rows with duplicate participant-session keys:",
          len(duplicate_qc))

    if not duplicate_qc.empty:
        print("\nDuplicate examples:")
        print(duplicate_qc.head(10).to_string(index=False))

    # Only retain unambiguous QC records for matching
    qc_unique = qc_df[
        ~qc_df.duplicated(keys, keep=False)
    ].copy()

    # ------------------------------------------------
    # 2. Merge QC information with MRI inventory
    # ------------------------------------------------

    matched = mri_df.merge(
        qc_unique[
            keys + [
                "euler",
                "across_rater_average",
                "qc_determination"
            ]
        ],
        on=keys,
        how="left",
        validate="many_to_one"
    )

    # ------------------------------------------------
    # 3. Participant-level QC availability
    # ------------------------------------------------

    participant_qc = (
        matched.groupby("participant_id")
        .agg(
            qc_available=("qc_determination",
                          lambda x: x.notna().any()),
            qc_results=("qc_determination",
                        lambda x: ", ".join(
                            sorted(set(x.dropna().astype(str)))
                        ) or "No QC record")
        )
        .reset_index()
    )

    participant_qc = cohort[
        ["participant_id", "diagnosis", "target", "cohort_block"]
    ].merge(
        participant_qc,
        on="participant_id",
        how="left"
    )

    participant_qc["qc_available"] = (
        participant_qc["qc_available"].fillna(False)
    )

    print("\n========== PARTICIPANT QC COVERAGE ==========")
    print(participant_qc["qc_available"].value_counts())

    print("\n========== QC DETERMINATION ==========")
    print(
        matched["qc_determination"]
        .value_counts(dropna=False)
    )

    print("\n========== QC BY DIAGNOSIS ==========")
    print(pd.crosstab(
        participant_qc["diagnosis"],
        participant_qc["qc_results"]
    ))

    print("\n========== QC BY COHORT BLOCK ==========")
    print(pd.crosstab(
        participant_qc["cohort_block"],
        participant_qc["qc_available"]
    ))

    # ------------------------------------------------
    # 4. Participants without QC records
    # ------------------------------------------------

    missing_qc = participant_qc[
        ~participant_qc["qc_available"]
    ]

    print("\n========== PARTICIPANTS WITHOUT QC ==========")
    print("Count:", len(missing_qc))
    print(
        missing_qc[
            ["participant_id", "diagnosis", "cohort_block"]
        ].to_string(index=False)
    )

    # ------------------------------------------------
    # 5. Save merged QC inventory
    # ------------------------------------------------

    output_dir = OUT

    matched.to_csv(
        output_dir / "mri_inventory_with_qc.csv",
        index=False
    )

    participant_qc.to_csv(
        output_dir / "participant_qc_summary_592.csv",
        index=False
    )

    print("\nSaved:")
    print(output_dir / "mri_inventory_with_qc.csv")
    print(output_dir / "participant_qc_summary_592.csv")


    # Origin: preprocessing notebook cell 10 (zero-based).
    import pandas as pd
    from pathlib import Path



    # Load MRI inventory
    mri_df = pd.read_csv(OUT / "mri_inventory_592.csv")

    # Load QC reference
    qc_df = pd.read_csv(
        QC_TSV,
        sep="\t"
    )

    # Normalize identifiers
    for df in [mri_df, qc_df]:
        df["participant_id"] = (
            df["participant_id"].astype(str).str.strip()
        )

    # Recover MRI session from path
    def extract_session(path):
        for part in Path(path).parts:
            if part.startswith("ses-"):
                return part.replace("ses-", "", 1)
        return None

    mri_df["session_id"] = mri_df["path"].apply(extract_session)

    qc_df["session_id"] = (
        qc_df["session_id"]
        .astype(str)
        .str.replace(r"^ses-", "", regex=True)
    )

    keys = ["participant_id", "session_id"]

    # Match QC rows to MRI files
    matched = mri_df.merge(
        qc_df[
            keys + [
                "euler",
                "across_rater_average",
                "qc_determination"
            ]
        ],
        on=keys,
        how="left",
        validate="many_to_one",
        indicator=True
    )

    # Crucial distinction: existence of QC row vs determination
    matched["qc_record_found"] = matched["_merge"].eq("both")

    # ------------------------------------------------
    # 1. MRI-file-level QC matching
    # ------------------------------------------------

    print("========== MRI FILE-LEVEL QC ==========")

    print("Total MRI files:", len(matched))
    print("Files with matching QC record:",
          matched["qc_record_found"].sum())
    print("Files without matching QC record:",
          (~matched["qc_record_found"]).sum())

    print("\nQC determination counts:")
    print(matched["qc_determination"].value_counts(dropna=False))

    print("\nQC records with blank determination:")
    print(
        (
            matched["qc_record_found"] &
            matched["qc_determination"].isna()
        ).sum()
    )

    # ------------------------------------------------
    # 2. Create unique participant-session QC table
    # ------------------------------------------------

    session_qc = matched.drop_duplicates(
        subset=keys
    ).copy()

    print("\n========== UNIQUE SESSION QC ==========")
    print("Participant-session pairs:", len(session_qc))
    print("Pairs with QC records:",
          session_qc["qc_record_found"].sum())
    print("Pairs without QC records:",
          (~session_qc["qc_record_found"]).sum())

    # ------------------------------------------------
    # 3. Participant-level QC summary
    # ------------------------------------------------

    def get_statuses(series):
        values = sorted(set(series.dropna().astype(str)))
        return ", ".join(values) if values else "Blank/Unavailable"

    participant_qc = (
        session_qc.groupby("participant_id")
        .agg(
            qc_sessions_matched=("qc_record_found", "sum"),
            total_mri_sessions=("session_id", "nunique"),
            qc_statuses=("qc_determination", get_statuses)
        )
        .reset_index()
    )

    # Add the cohort labels
    cohort = pd.read_csv(
        COHORT_CSV,
        dtype=str
    )

    participant_qc = cohort[
        ["participant_id", "diagnosis", "target", "cohort_block"]
    ].merge(
        participant_qc,
        on="participant_id",
        how="left"
    )

    participant_qc["qc_sessions_matched"] = (
        participant_qc["qc_sessions_matched"].fillna(0).astype(int)
    )

    participant_qc["qc_record_found"] = (
        participant_qc["qc_sessions_matched"] > 0
    )

    participant_qc["qc_statuses"] = (
        participant_qc["qc_statuses"].fillna("No matching QC row")
    )

    print("\n========== CORRECTED PARTICIPANT QC ==========")

    print("Total participants:", len(participant_qc))
    print("\nQC record availability:")
    print(participant_qc["qc_record_found"].value_counts())

    print("\nParticipant QC status combinations:")
    print(participant_qc["qc_statuses"].value_counts())

    print("\nQC coverage by diagnosis:")
    print(
        pd.crosstab(
            participant_qc["diagnosis"],
            participant_qc["qc_record_found"]
        )
    )

    # ------------------------------------------------
    # 4. Inspect all multiple-acquisition participants
    # ------------------------------------------------

    scan_counts = matched.groupby("participant_id").size()

    multiple_ids = scan_counts[scan_counts > 1].index

    multiple_scans = matched[
        matched["participant_id"].isin(multiple_ids)
    ].copy()

    print("\n========== MULTIPLE MRI ACQUISITIONS ==========")
    print("Participants:", len(multiple_ids))
    print("MRI files:", len(multiple_scans))

    session_counts = multiple_scans.groupby(
        "participant_id"
    )["session_id"].nunique()

    print("\nMultiple MRI participants with:")
    print("One session:", (session_counts == 1).sum())
    print("Multiple sessions:", (session_counts > 1).sum())

    display(
        multiple_scans[
            [
                "participant_id",
                "session_id",
                "acquisition",
                "run",
                "json_exists",
                "qc_record_found",
                "qc_determination",
                "euler",
                "across_rater_average",
                "filename",
                "path"
            ]
        ].sort_values(
            ["participant_id", "session_id", "acquisition"]
        )
    )

    # ------------------------------------------------
    # 5. Save corrected records
    # ------------------------------------------------

    matched.drop(columns=["_merge"]).to_csv(
        OUT / "mri_inventory_with_qc_checked.csv",
        index=False
    )

    participant_qc.to_csv(
        OUT / "participant_qc_summary_corrected.csv",
        index=False
    )

    print("\nSaved corrected QC files in:", OUT)


    # Origin: preprocessing notebook cell 12 (zero-based).
    import pandas as pd
    import re
    from pathlib import Path


    # Load authoritative cohort and MRI inventory
    cohort = pd.read_csv(
        COHORT_CSV,
        dtype=str
    )

    mri_df = pd.read_csv(
        OUT / "mri_inventory_with_qc_checked.csv",
        dtype=str
    )

    # Acquisition priority
    priority = {
        "HCP": 0,
        "VNavNorm": 1,
        "VNav": 2,
        "Unspecified": 3
    }

    def extract_run(filename):
        match = re.search(r"run-(\d+)", str(filename))
        return int(match.group(1)) if match else 0

    # Clean metadata
    mri_df["acquisition"] = mri_df["acquisition"].fillna("Unspecified")
    mri_df["acq_priority"] = (
        mri_df["acquisition"].map(priority).fillna(4)
    )
    mri_df["run_priority"] = mri_df["filename"].apply(extract_run)

    # Confirm all paths exist
    mri_df["file_exists"] = mri_df["path"].apply(
        lambda x: Path(x).is_file()
    )

    assert mri_df["file_exists"].all(), "Some MRI files are missing!"

    # Sort by acquisition priority and run number
    mri_df = mri_df.sort_values(
        ["participant_id", "acq_priority", "run_priority", "filename"]
    )

    # Select exactly one MRI per participant
    selected = (
        mri_df.groupby("participant_id", as_index=False)
        .first()
    )

    # Merge diagnosis and cohort information
    selected = cohort.merge(
        selected,
        on="participant_id",
        how="left",
        validate="one_to_one"
    )

    # Validate participant matching
    assert len(selected) == 592
    assert selected["participant_id"].nunique() == 592
    assert selected["path"].notna().all()
    assert selected["file_exists"].all()

    # Save final manifest
    selected_path = OUT / "selected_mri_manifest_592.csv"
    selected.to_csv(selected_path, index=False)

    print("========== FINAL MRI SELECTION ==========")
    print("Participants:", len(selected))
    print("Unique participants:", selected["participant_id"].nunique())

    print("\nSelected acquisition counts:")
    print(selected["acquisition"].value_counts())

    print("\nSelected diagnosis counts:")
    print(selected["diagnosis"].value_counts())

    print("\nQC distribution:")
    print(selected["qc_determination"].value_counts(dropna=False))

    print("\nFirst 10 selected scans:")
    print(
        selected[
            ["participant_id", "diagnosis", "acquisition", "filename"]
        ].head(10).to_string(index=False)
    )

    print("\nManifest saved:", selected_path)


    # Origin: preprocessing notebook cell 17 (zero-based).
    import pandas as pd
    import torch
    import gc
    from pathlib import Path
    from deepmriprep import run_preprocess

    # ==========================================
    # CONFIGURATION
    # ==========================================


    MANIFEST = OUT / "selected_mri_manifest_592.csv"

    OUTPUT_ROOT = OUT / "deepmriprep_592"

    OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

    PROGRESS_FILE = OUT / "preprocessing_progress_592.csv"

    BATCH_SIZE = 8

    # ==========================================
    # LOAD AND VALIDATE COHORT
    # ==========================================

    selected = pd.read_csv(MANIFEST)

    assert len(selected) == 592
    assert selected["participant_id"].nunique() == 592
    assert selected["path"].apply(
        lambda p: Path(p).is_file()
    ).all()

    print("Participants:", len(selected))
    print("GPU:", torch.cuda.get_device_name(0))

    # ==========================================
    # CHECK EXISTING OUTPUTS
    # ==========================================

    def outputs_present(participant_id):

        files = [
            p for p in OUTPUT_ROOT.rglob("*")
            if p.is_file() and participant_id in str(p)
        ]

        names = [p.name.lower() for p in files]

        has_mwp1 = any("mwp1" in n for n in names)
        has_mwp2 = any("mwp2" in n for n in names)
        has_tiv = any("tiv" in n for n in names)

        return has_mwp1 and has_mwp2 and has_tiv


    # ==========================================
    # CHECKPOINT MANAGEMENT
    # ==========================================

    if PROGRESS_FILE.exists():
        old = pd.read_csv(PROGRESS_FILE, dtype=str)
        progress = {
            row["participant_id"]: row.to_dict()
            for _, row in old.iterrows()
        }
    else:
        progress = {}


    def save_progress(pid, status, output_folder, error=""):

        progress[pid] = {
            "participant_id": pid,
            "status": status,
            "output_folder": str(output_folder),
            "error": str(error)[:1000]
        }

        pd.DataFrame(
            list(progress.values())
        ).to_csv(PROGRESS_FILE, index=False)


    # ==========================================
    # IDENTIFY UNPROCESSED PARTICIPANTS
    # ==========================================

    pending = []

    for _, row in selected.iterrows():

        pid = row["participant_id"]

        if outputs_present(pid):
            save_progress(
                pid,
                "completed",
                OUTPUT_ROOT,
                "Existing valid outputs"
            )
        else:
            pending.append(row)

    print("\nAlready completed:", 592 - len(pending))
    print("Remaining:", len(pending))


    # ==========================================
    # RUN PREPROCESSING IN BATCHES
    # ==========================================

    for start in range(0, len(pending), BATCH_SIZE):

        batch = pending[start:start + BATCH_SIZE]

        batch_number = start // BATCH_SIZE + 1

        batch_dir = OUTPUT_ROOT / f"batch_{batch_number:03d}"
        batch_dir.mkdir(parents=True, exist_ok=True)

        print("\n====================================")
        print("BATCH:", batch_number)
        print("Participants:", len(batch))
        print("====================================")

        paths = [str(row["path"]) for row in batch]

        try:

            result = run_preprocess(
                paths,
                output_dir=str(batch_dir),
                outputs="vbm",
                dir_format="sub",
                no_gpu=False
            )

            # Verify individual participant outputs
            failed = []

            for row in batch:

                pid = row["participant_id"]

                if outputs_present(pid):

                    save_progress(
                        pid,
                        "completed",
                        batch_dir
                    )

                    print("SUCCESS:", pid)

                else:
                    failed.append(row)

            # Retry participants with incomplete outputs
            if failed:

                print("\nRetrying incomplete participants individually.")

                for row in failed:

                    pid = row["participant_id"]

                    single_dir = (
                        OUTPUT_ROOT / "individual_retries" / pid
                    )

                    single_dir.mkdir(
                        parents=True,
                        exist_ok=True
                    )

                    try:

                        run_preprocess(
                            [str(row["path"])],
                            output_dir=str(single_dir),
                            outputs="vbm",
                            dir_format="sub",
                            no_gpu=False
                        )

                        if outputs_present(pid):

                            save_progress(
                                pid,
                                "completed",
                                single_dir
                            )

                            print("RETRY SUCCESS:", pid)

                        else:

                            save_progress(
                                pid,
                                "failed",
                                single_dir,
                                "Expected VBM outputs missing"
                            )

                            print("RETRY INCOMPLETE:", pid)

                    except Exception as e:

                        save_progress(
                            pid,
                            "failed",
                            single_dir,
                            repr(e)
                        )

                        print("RETRY FAILED:", pid, repr(e))

                    gc.collect()
                    torch.cuda.empty_cache()

        except Exception as e:

            print("BATCH ERROR:", repr(e))
            print("Retrying this batch participant by participant.")

            for row in batch:

                pid = row["participant_id"]

                if outputs_present(pid):
                    save_progress(pid, "completed", batch_dir)
                    continue

                single_dir = (
                    OUTPUT_ROOT / "individual_retries" / pid
                )

                single_dir.mkdir(
                    parents=True,
                    exist_ok=True
                )

                try:

                    run_preprocess(
                        [str(row["path"])],
                        output_dir=str(single_dir),
                        outputs="vbm",
                        dir_format="sub",
                        no_gpu=False
                    )

                    status = (
                        "completed"
                        if outputs_present(pid)
                        else "failed"
                    )

                    save_progress(
                        pid,
                        status,
                        single_dir,
                        "" if status == "completed"
                        else "Expected VBM outputs missing"
                    )

                    print(status.upper(), pid)

                except Exception as individual_error:

                    save_progress(
                        pid,
                        "failed",
                        single_dir,
                        repr(individual_error)
                    )

                    print("FAILED:", pid, repr(individual_error))

                gc.collect()
                torch.cuda.empty_cache()

        # Save checkpoint after every batch
        pd.DataFrame(
            list(progress.values())
        ).to_csv(PROGRESS_FILE, index=False)

        gc.collect()
        torch.cuda.empty_cache()

        completed = sum(
            r["status"] == "completed"
            for r in progress.values()
        )

        print("\nOVERALL COMPLETED:", completed, "/ 592")

    # ==========================================
    # FINAL SUMMARY
    # ==========================================

    final_progress = pd.read_csv(PROGRESS_FILE)

    print("\n========== FINAL PREPROCESSING SUMMARY ==========")

    print(final_progress["status"].value_counts())

    print("\nCompleted:",
          (final_progress["status"] == "completed").sum())

    print("Failed:",
          (final_progress["status"] == "failed").sum())

    print("\nOutput directory:", OUTPUT_ROOT)
    print("Progress file:", PROGRESS_FILE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", required=True, type=Path, help="Authorized root containing participant trees")
    parser.add_argument("--cohort-csv", required=True, type=Path, help="Authorized original 592-participant manifest")
    parser.add_argument("--qc-tsv", required=True, type=Path, help="Authorized original HBN T1 QC table")
    parser.add_argument("--out", required=True, type=Path, help="Restricted work root outside repository")
    args = parser.parse_args()
    root, cohort, qc, out = [p.resolve() for p in (args.dataset_root,args.cohort_csv,args.qc_tsv,args.out)]
    checkout = Path(__file__).resolve().parents[2]
    if any(p.is_relative_to(checkout) for p in (root,cohort,qc,out)):
        parser.error("Authorized inputs and generated data must be kept outside the checkout.")
    if not root.is_dir() or not cohort.is_file() or not qc.is_file():
        parser.error("The authorized inputs were not found.")
    if not any((root / k).is_dir() for k in ("participants","participants_additions")):
        parser.error("Participant trees were not found in the authorized root.")
    try:
        installed = version("deepmriprep")
    except PackageNotFoundError:
        installed = None
    if installed != "0.3.0":
        parser.error("Use the archived DeepMRIPrep 0.3.0 environment.")
    import torch
    if not torch.cuda.is_available():
        parser.error("An authorized CUDA device is required for this archived pipeline.")
    if not __debug__:
        parser.error("Do not disable the archived validation assertions.")
    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        # This log may contain local paths/identifiers and must remain private.
        with (out / "preprocessing-private.log").open("a", encoding="utf-8") as log:
            with redirect_stdout(log), redirect_stderr(log):
                try:
                    pipeline(root, cohort, qc, out)
                except Exception:
                    import traceback
                    traceback.print_exc()
                    raise
    except Exception:
        sys.exit("MRI pipeline stopped. Inspect the private log locally.")
    print("MRI preprocessing finished. Keep all outputs and logs private.")


if __name__ == "__main__":
    main()
