"""Operator-only registration of source-verified HBN behavioral records."""
import argparse
import hashlib
import json
import math
import time
from contextlib import closing
from datetime import date
from pathlib import Path
from uuid import uuid4

from auth import db
from model3_intake import SITE_CODES, recording_assets


def finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_record(record):
    if record.get("protocol") != "HBN_ACE_SAAT" or record.get("rt_representation") != "original_HBN_source":
        raise ValueError("Use original HBN SAAT records and their original RT values.")
    for key in ("age", "NIH7_Flanker", "NIH7_Card"):
        value = record.get(key)
        if not finite_number(value) or value <= 0:
            raise ValueError(f"Missing valid {key}.")
    for condition in ("sustained", "impulsive"):
        trials = record.get(condition)
        if not isinstance(trials, list) or len(trials) != 40:
            raise ValueError(f"Expected 40 original {condition} trials.")
        for trial in trials:
            if (not isinstance(trial, dict) or set(trial) != {"outcome", "rt"}
                    or trial["outcome"] not in ("hit", "miss", "false alarm", "correct rejection")
                    or (trial["rt"] is not None and not finite_number(trial["rt"]))):
                raise ValueError(f"Invalid original {condition} trial.")
    return {"schema_version": 1, **{key: record[key] for key in (
        "age", "protocol", "rt_representation", "NIH7_Flanker", "NIH7_Card", "sustained", "impulsive",
    )}}


def register(conn, session_id, manifest, pdf=None):
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    session = conn.execute("""SELECT s.*,m.age FROM assessment_sessions s
        JOIN multimodal_intake m USING(session_id)
        WHERE s.session_id=? AND s.analysis_type='multimodal' AND s.consent_status='acknowledged'
        AND s.status NOT IN ('cancelled','completed')""", (session_id,)).fetchone()
    if not session:
        raise ValueError("Expected an editable multimodal analysis with documented permission.")
    if conn.execute("SELECT 1 FROM report_jobs WHERE session_id=? AND status IN ('queued','running','completed')", (session_id,)).fetchone():
        raise ValueError("This analysis already has an active or completed job.")
    assets = recording_assets(conn, session)
    if set(assets) != {"eeg", "mri"} or any(manifest.get(key + "_asset_id") != row["asset_id"] for key, row in assets.items()):
        raise ValueError("The approved recording asset IDs must match the active EEG and MRI bundles.")
    site = manifest.get("mri_site_acquisition")
    if site not in SITE_CODES:
        raise ValueError("Document one of the two supported HBN MRI acquisition categories.")
    declared_site = assets["mri"].get("declared_site_acquisition")
    if declared_site and declared_site != site:
        raise ValueError("The approved MRI acquisition conflicts with the acquisition JSON.")
    if any(manifest.get(key) is not True for key in ("same_participant_confirmed", "same_visit_confirmed", "authorized_use_confirmed")):
        raise ValueError("Confirm participant, assessment visit, and research-use authorization.")
    association = {}
    for key in ("operator_reference", "acquisition_reference", "association_reference"):
        value = manifest.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 240:
            raise ValueError(f"Provide protected provenance in {key}.")
        association[key] = value.strip()

    if source_id := manifest.get("source_id"):
        if any(key in manifest for key in ("behavior", "assessment_date", "saat_reference", "nih_reference")) or pdf is not None:
            raise ValueError("A reused source is immutable. Provide its source ID and new association evidence only.")
        source = conn.execute("""SELECT record_json FROM amfn_behavior_sources WHERE source_id=? AND owner_user_id=?""",
                              (source_id, session["owner_user_id"])).fetchone()
        if not source or json.loads(source["record_json"])["age"] != session["age"]:
            raise ValueError("Previous source not found for this account and acquisition age.")
    else:
        record = validate_record(manifest.get("behavior") or {})
        if record["age"] != session["age"]:
            raise ValueError("Use the documented original age at acquisition in both records.")
        day = date.fromisoformat(manifest["assessment_date"])
        if day > date.today():
            raise ValueError("The source assessment date cannot be in the future.")
        evidence = {}
        for key in ("saat_reference", "nih_reference"):
            value = manifest.get(key)
            if not isinstance(value, str) or not value.strip() or len(value) > 240:
                raise ValueError(f"Provide protected provenance in {key}.")
            evidence[key] = value.strip()
        if pdf and (len(pdf) > 8 * 1024**2 or not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-1024:]):
            raise ValueError("Provide a complete, independently verified PDF smaller than 8 MB.")
        pdf_sha = hashlib.sha256(pdf).hexdigest() if pdf else None
        if pdf_sha:
            # A descriptive Focus export can never attest to standardized scores.
            cached = conn.execute("SELECT 1 FROM behavioral_sessions WHERE owner_user_id=? AND cognitive_pdf=?",
                                  (session["owner_user_id"], pdf)).fetchone()
            collision = conn.execute("SELECT 1 FROM amfn_behavior_sources WHERE owner_user_id=? AND pdf_sha256=?",
                                     (session["owner_user_id"], pdf_sha)).fetchone()
            if cached or collision:
                raise ValueError("This PDF is a descriptive export or is already registered. Reuse an existing verified source by ID.")
        source_id = str(uuid4())
        conn.execute("""INSERT INTO amfn_behavior_sources
            (source_id,owner_user_id,assessment_date,record_json,evidence_json,pdf_sha256) VALUES (?,?,?,?,?,?)""",
                     (source_id, session["owner_user_id"], day.isoformat(), json.dumps(record, allow_nan=False),
                      json.dumps(evidence), pdf_sha))
    conn.execute("""INSERT INTO amfn_behavior_grants
        (session_id,source_id,eeg_asset_id,mri_asset_id,site_acquisition,association_json)
        VALUES (?,?,?,?,?,?) ON CONFLICT(session_id,source_id) DO UPDATE SET
        eeg_asset_id=excluded.eeg_asset_id,mri_asset_id=excluded.mri_asset_id,
        site_acquisition=excluded.site_acquisition,association_json=excluded.association_json,selected=0""",
        (session_id, source_id, assets["eeg"]["asset_id"], assets["mri"]["asset_id"], site, json.dumps(association)))
    conn.execute("UPDATE assessment_sessions SET updated_at=? WHERE session_id=?", (int(time.time()), session_id))
    return source_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session_id")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--pdf", type=Path, help="Optional independently verified PDF for this exact source")
    args = parser.parse_args()
    try:
        if args.pdf:
            with args.pdf.open("rb") as stream:
                pdf = stream.read(8 * 1024**2 + 1)
        else:
            pdf = None
        with closing(db()) as conn, conn:
            source = register(conn, args.session_id, json.loads(args.manifest.read_text()), pdf)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"Registration rejected: {exc}\n")
    print(f"Behavioral source registered: {source}")


if __name__ == "__main__":
    main()
