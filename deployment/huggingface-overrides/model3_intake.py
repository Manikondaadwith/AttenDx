"""Authorization and readiness for the private Model 3 workflow."""
import hashlib
import json
import os
import time
from pathlib import Path

from fastapi import HTTPException

MODEL_VERSION = "AMFN-Model-3"
SITE_CODES = {"HBNsiteCBIC|VNavNorm", "HBNsiteRU|HCP"}
COGNITION_BLOCKER = "Complete the browser cognitive assessment or select an original HBN source."
def browser_proxies_enabled():
    # The deployed experimental worker supports proxy inputs. Local research
    # inference still requires original measurements.
    return os.getenv("ATTENDX_MRI_DEVICE") == "queue"


UPLOAD_ROOT = Path(__file__).with_name("uploads")
HANDOFF = Path(__file__).resolve().parents[1] / "AttenDx_Model3_Integration_Handoff"


def scientific_python():
    return os.environ.get("ATTENDX_SCIENTIFIC_PYTHON", str(Path.home() / ".local/share/attendx-model3/bin/python"))


def infrastructure_blocker():
    if os.getenv("ATTENDX_MRI_ASSETS_READY") == "0":
        return "MRI runtime provisioning failed. Ask the operator to check the Space startup logs."
    from recording_uploads import enabled, ROOT
    from scientific_capacity import start_blocker
    if not enabled() or Path(os.getenv("ATTENDX_UPLOAD_DIR", "")) != ROOT:
        return "Authorized persistent recording storage is unavailable."
    if not os.access(scientific_python(), os.X_OK):
        return "Scientific Python is unavailable."
    if not os.getenv("ATTENDX_HF_WORKER_TOKEN", "").strip():
        return "Private GPU worker token is unavailable."
    if os.getenv("ATTENDX_MRI_DEVICE") != "queue":
        return "Private MRI dispatch is not configured."
    if not all((Path(__file__).resolve().parent / "model3_private" / name).is_file()
               for name in ("MODEL3_DEPLOYMENT.joblib", "deployment_manifest.json", "model3_contract.json")):
        return "Frozen Model 3 artifacts are unavailable."
    return start_blocker()


def runtime_blocker():
    if blocker := infrastructure_blocker():
        return blocker
    from report_jobs import _worker
    if _worker is None or not _worker.is_alive():
        return "The private report queue is not running. Check the Space logs."
    return None


def recording_assets(conn, session):
    rows = conn.execute("""SELECT asset_id,modality,storage_path,sha256,validation_details_json
        FROM uploaded_assets WHERE session_id=? AND owner_user_id=? AND participant_id=?
        AND upload_status='uploaded' AND validation_status='passed' ORDER BY uploaded_at,rowid""",
        (session["session_id"], session["owner_user_id"], session["participant_id"]))
    assets = {}
    for row in rows:
        details = json.loads(row["validation_details_json"] or "{}")
        if row["sha256"] and details.get("sidecar_sha256"):
            assets[row["modality"]] = {**dict(row), "sha256": details.get("primary_sha256", row["sha256"]), "sidecars": details["sidecar_sha256"]}
            if "declared_site_acquisition" in details:
                assets[row["modality"]]["declared_site_acquisition"] = details["declared_site_acquisition"]
            del assets[row["modality"]]["validation_details_json"]
    return assets


def available_sources(conn, session, assets):
    if set(assets) != {"eeg", "mri"} or session["consent_status"] != "acknowledged":
        return []
    from compatible_pdf import reusable_sources
    from cognitive_reuse import PREFIX, browser_sources

    live = conn.execute("""SELECT s.source_id,s.assessment_date,s.pdf_sha256,s.issued_pdf_sha256,s.record_json,s.evidence_json,
        s.issuer,g.site_acquisition,g.association_json,g.selected FROM amfn_behavior_grants g JOIN amfn_behavior_sources s USING(source_id)
        WHERE g.session_id=? AND s.owner_user_id=? AND g.eeg_asset_id=? AND g.mri_asset_id=?
        ORDER BY s.assessment_date DESC,s.source_id""", (session["session_id"], session["owner_user_id"],
        assets["eeg"]["asset_id"], assets["mri"]["asset_id"])).fetchall()

    details = conn.execute("SELECT * FROM multimodal_intake WHERE session_id=?", (session["session_id"],)).fetchone()
    reusable = reusable_sources(conn, session, assets, details)
    eligible_ids = {row["source_id"] for row in reusable}
    compatible = {row["source_id"]: dict(row) for row in live
                  if not row["source_id"].startswith(PREFIX)
                  and json.loads(row["association_json"]).get("operator_reference") != "Authenticated owner attestation"
                  and (row["issuer"] is None or row["source_id"] in eligible_ids)}
    for row in reusable:
        signed = compatible.setdefault(row["source_id"], {**dict(row), "site_acquisition": row["acquisition"], "association_json": "{}", "selected": 0})
        signed.update(source_kind="signed", source_category="verified_import", pdf_status="ready")
    if browser_proxies_enabled():
        selected = {row["source_id"] for row in live if row["selected"]}
        compatible.update((row["source_id"], row) for row in browser_sources(conn, session, details, assets, selected))
    return sorted(compatible.values(), key=lambda row: row["assessment_date"], reverse=True)


def select_source(conn, session_id, source_id):
    conn.execute("UPDATE amfn_behavior_grants SET selected=0 WHERE session_id=? AND selected=1", (session_id,))
    conn.execute("UPDATE amfn_behavior_grants SET selected=1 WHERE session_id=? AND source_id=?", (session_id, source_id))


def scientific_inputs(conn, session):
    assets = recording_assets(conn, session)
    details = conn.execute("SELECT * FROM multimodal_intake WHERE session_id=?", (session["session_id"],)).fetchone()
    sources = available_sources(conn, session, assets)
    source = next((row for row in sources if row["selected"]), None)
    if not source:
        source = next((row for row in sources if row.get("fresh")), None)
    blockers = []
    if not details or session["consent_status"] != "acknowledged":
        blockers.append("Complete the assessment details and permission.")
    if set(assets) != {"eeg", "mri"}:
        blockers.append("Add compatible EEG and MRI recording bundles.")
    if not source:
        blockers.append("Complete or select a compatible cognitive assessment." if browser_proxies_enabled() else COGNITION_BLOCKER)
    if error := runtime_blocker():
        blockers.append(error)
    snapshot = None
    if not blockers:
        behavior = json.loads(source["record_json"])
        evidence = {**json.loads(source["evidence_json"]), **json.loads(source["association_json"]),
                    "assessment_date": source["assessment_date"]}
        historical = bool(source["issuer"] and behavior.get("score_provenance", {}).get("source_mode")
                          == "historical_hbn_participant_v1")
        from pdf_delivery import cognitive_document_reference
        reference = cognitive_document_reference(session, details, source)
        snapshot = {
            "session_id": session["session_id"], "participant_id": session["participant_id"],
            "session_date": session["session_date"], "assets": assets,
            "age": behavior["age"] if historical else details["age"], "sex_male": details["sex_male"],
            "site_acquisition": source["site_acquisition"],
            "behavior_source_id": source["source_id"],
            "cognitive_pdf_reference": reference,
            "behavior": behavior, "behavior_evidence": evidence,
        }
    return blockers, sources, source, snapshot


def submit_scientific_job(session_id, owner, expected_source=None):
    from contextlib import closing
    from datetime import datetime, timezone
    from uuid import uuid4
    from auth import account_email_enabled, db
    from multimodal import ensure_editable
    from report_jobs import public_job, wake_worker

    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        session = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=? AND owner_user_id=?",
                               (session_id, owner)).fetchone()
        if not session:
            raise HTTPException(404, "This multimodal analysis was not found.")
        if session["analysis_type"] != "multimodal":
            raise HTTPException(409, "Model 3 requires a verified multimodal analysis.")
        existing = conn.execute("""SELECT * FROM report_jobs WHERE session_id=? AND owner_user_id=?
            AND kind='multimodal' AND status IN ('queued','running','completed')""", (session_id, owner)).fetchone()
        if existing:
            if expected_source is not None and json.loads(existing["inputs_json"]).get("behavior_source_id") != expected_source:
                raise HTTPException(409, "This analysis already contains a different cognitive source.")
            return public_job(existing, conn)
        ensure_editable(conn, session)
        blockers, _, _, snapshot = scientific_inputs(conn, session)
        if blockers:
            raise HTTPException(409, " ".join(blockers))
        if expected_source is not None and snapshot.get("behavior_source_id") != expected_source:
            raise HTTPException(409, "The selected cognitive source changed. Confirm the assessment again.")
        reference = snapshot.get("cognitive_pdf_reference")
        if reference and reference.get("kind") == "browser_attempt":
            from cognitive_reuse import stored_browser_pdf
            original_pdf = stored_browser_pdf(conn, owner, reference["attempt_id"])
            if original_pdf is not None:
                reference["pdf_fingerprint"] = hashlib.sha256(original_pdf).hexdigest()
        encoded = json.dumps(snapshot, sort_keys=True, allow_nan=False)
        fingerprint = hashlib.sha256((MODEL_VERSION + encoded).encode()).hexdigest()
        delivery = conn.execute("SELECT email_delivery FROM multimodal_intake WHERE session_id=?", (session_id,)).fetchone()[0]
        from mail_delivery import email_preference_enabled
        consent = session["consent_data_json"]
        recipient = conn.execute("SELECT email FROM users WHERE user_id=? AND email_verified=1",(owner,)).fetchone()
        if not recipient or not account_email_enabled(conn,owner) or not email_preference_enabled(consent):
            delivery = "disabled"
        now = datetime.now(timezone.utc).isoformat()
        conn.execute("""INSERT INTO report_jobs
            (job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,kind,status,phase,email_status,email_delivery)
            VALUES(?,?,?,?,?,?,'multimodal','queued','queued','disabled',?)
            ON CONFLICT(session_id,fingerprint) DO UPDATE SET status='queued',phase='queued',lease_until=0,
            error=NULL,created_at=excluded.created_at,email_delivery=excluded.email_delivery WHERE report_jobs.status='failed'""",
            (str(uuid4()), session_id, owner, fingerprint, encoded, now, delivery))
        job = conn.execute("SELECT * FROM report_jobs WHERE session_id=? AND fingerprint=?", (session_id, fingerprint)).fetchone()
        from report_lifecycle import record_submission
        record_submission(conn,job["job_id"],time.time())
    wake_worker()
    return public_job(job)
