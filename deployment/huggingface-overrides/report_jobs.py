"""Durable report queue, immutable input snapshots and report delivery."""
import hashlib
import json
import logging
import os
import sqlite3
import struct
import threading
import time
import uuid
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import HTTPException

from auth import account_email_enabled, db, send_email
from mail_delivery import (COGNITIVE_FILENAME, MULTIMODAL_FILENAME, DeliveryUncertain,
                           email_preference_enabled, report_attachment_authorized, report_notification,
                           retire_expired_delivery, validated_pdfs)
from report_lifecycle import (PDF_NOTICE_ATTEMPT, PDF_RETRY_DELAYS, deliver_notice_next, enqueue_notice,
                              processing_status, public_progress, record_interruption, record_phase, record_start, set_document_state)
from report_pdf import render_pdf as _render_pdf
from file_validation import edf_timeline_preview, matlab_eeg_timeline_preview, nifti_intensity_preview

render_pdf = _render_pdf

VERSION = "descriptive-session-v2"
TASK_VERSION = "attendx-flanker-cardsort-v2"
FOCUS_VERSION = "attendx-focus-exploratory-v1"
SHORT_FOCUS_VERSION = "attendx-focus-short-v2"
RESEARCH_FOCUS_VERSION = "attendx-focus-research-v3"
LIVE_FOCUS_VERSIONS = (SHORT_FOCUS_VERSION, RESEARCH_FOCUS_VERSION)
log = logging.getLogger("attendx.reports")
_wake = threading.Event()
_mail_wake = threading.Event()
_stop = threading.Event()
_worker = None
_mail_worker = None


def behavioral_report(data: dict | None, status: str | None, task_version: str | None) -> dict:
    if not data:
        return {"status": status or "not_available", "task_version": task_version, "tasks": [], "summary": "No behavioral task measurements were recorded for this session."}
    summaries = data.get("task_summaries") or {}
    features = data.get("features") or {}
    flanker = summaries.get("flanker") or {}
    card = summaries.get("card_sort") or {}
    if not flanker:
        flanker = {key: value for key, value in features.items() if key.startswith("attendx_flanker_")}
    if not card:
        card = {key: value for key, value in features.items() if key.startswith("attendx_dccs_")}
    tasks = []
    if flanker:
        tasks.append({
            "id": "focus", "name": "Focus and response control (Flanker)",
            "accuracy": flanker.get("attendx_flanker_accuracy_overall"),
            "median_correct_rt_ms": flanker.get("attendx_flanker_median_rt_correct_ms"),
            "congruent_accuracy": flanker.get("attendx_flanker_accuracy_congruent"),
            "incongruent_accuracy": flanker.get("attendx_flanker_accuracy_incongruent"),
            "congruency_rt_cost_ms": flanker.get("attendx_flanker_congruency_rt_cost_ms"),
            "omission_count": flanker.get("attendx_flanker_omission_count"),
            "scored_trial_count": flanker.get("attendx_flanker_scored_trial_count"),
            "valid_trial_count": flanker.get("attendx_flanker_valid_trial_count"),
            "quality_flags": flanker.get("attendx_flanker_quality_flags", []),
            "plain_language": "This activity asks the participant to focus on a target while ignoring nearby distracting symbols. The summary describes responses in this task only.",
        })
    if card:
        tasks.append({
            "id": "rule_shift", "name": "Rule shifting (Card Sort)",
            "accuracy": card.get("attendx_dccs_accuracy_overall"),
            "median_correct_rt_ms": card.get("attendx_dccs_median_rt_correct_ms"),
            "switch_accuracy": card.get("attendx_dccs_accuracy_switch"),
            "repeat_accuracy": card.get("attendx_dccs_accuracy_repeat"),
            "switch_cost_ms": card.get("attendx_dccs_switch_cost_ms"),
            "omission_count": card.get("attendx_dccs_omission_count"),
            "perseverative_error_count": card.get("attendx_dccs_perseverative_error_count"),
            "scored_trial_count": card.get("attendx_dccs_scored_trial_count"),
            "valid_trial_count": card.get("attendx_dccs_valid_trial_count"),
            "quality_flags": card.get("attendx_dccs_quality_flags", []),
            "plain_language": "This activity asks the participant to sort by a changing rule, such as color or shape. The summary describes responses in this task only.",
        })
    return {
        "status": status or "not_available", "task_version": task_version,
        "completed_at": data.get("completed_at"), "tasks": tasks,
        "quality": data.get("metadata", {}),
        "saat": summaries.get("saat"),
        "summary": "Task scores are descriptive results from brief computer activities. They are not a diagnosis and should be interpreted in the context of age, testing conditions, and other information.",
    }


def public_job(row, conn=None, *, report_available=None):
    if row is None:
        return None
    result = {key: row[key] for key in ("job_id", "session_id", "kind", "phase", "status", "report_id", "email_status", "email_delivery", "error")}
    if conn is not None and row["kind"] in ("multimodal", "cognitive_mail"):
        progress = public_progress(conn, row, time.time())
        if row["kind"] != "multimodal":
            progress.pop("processing_status")
        result.update(progress)
    elif row["kind"] in ("multimodal", "cognitive_mail"):
        keys = row.keys()
        if "document_status" in keys:
            result["document_status"] = row["document_status"] or "unknown"
        if "email_attachment_count" in keys:
            result["email_attachment_count"] = row["email_attachment_count"]
        if row["kind"] == "multimodal" and "queued_at" in keys:
            result["processing_status"] = processing_status(
                row["status"], row["phase"], row["lease_until"], row["queued_at"],
                row["phase_started_at"], row["interrupted_at"], time.time())
    if conn is not None and row["kind"] == "multimodal" and row["status"] == "completed":
        report = conn.execute("""SELECT 1 FROM classification_reports r
            JOIN analysis_runs a ON a.run_id=r.run_id AND a.status='completed'
            WHERE r.report_id=? AND r.owner_user_id=? AND r.session_id=? AND r.model_version<>?""",
            (row["report_id"], row["owner_user_id"], row["session_id"], VERSION)).fetchone()
        report_available = bool(report)
    if report_available is False and row["kind"] == "multimodal" and row["status"] == "completed":
        result.update(report_id=None, status="failed", processing_status="failed",
                      error="The saved multimodal report is unavailable.")
    return result


def assessment_inputs(conn, session_id, owner):
    session = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=? AND owner_user_id=?", (session_id, owner)).fetchone()
    if session is None:
        raise HTTPException(status_code=404, detail="Assessment session was not found.")
    if session["analysis_type"] == "cognitive":
        raise HTTPException(status_code=409, detail="Standalone cognitive assessments use a cognitive report.")
    missing = [] if session["consent_status"] == "acknowledged" else ["Participant consent"]
    assets = {}
    for row in conn.execute("""SELECT asset_id,modality,original_filename,storage_path,validation_details_json,size_bytes,validation_status
            FROM uploaded_assets WHERE session_id=? AND owner_user_id=? AND upload_status='uploaded' AND size_bytes>0
            ORDER BY uploaded_at DESC,rowid DESC""", (session_id, owner)):
        assets.setdefault(row["modality"], dict(row))
    for modality in ("eeg", "mri"):
        if modality not in assets:
            missing.append(f"{modality.upper()} upload")

    task = conn.execute("""SELECT session_id,status,task_version,payload_json FROM behavioral_sessions
        WHERE assessment_session_id=? AND owner_user_id=? AND status='completed' AND task_version=?
        ORDER BY created_at DESC,rowid DESC LIMIT 1""", (session_id, owner, TASK_VERSION)).fetchone()
    data = json.loads(task["payload_json"]) if task else {}
    if not complete_tasks(data):
        missing.append("Completed Focus and Rule Shift tasks")
    snapshot = {"participant_id": session["participant_id"], "session_id": session_id,
                "session_date": session["session_date"], "assets": assets, "task_id": task["session_id"] if task else None,
                "behavioral": behavioral_report(data, "completed", TASK_VERSION) if task else None}
    return missing, snapshot


def focus_completed_tasks(events, version):
    """Return the number of complete, ordered task blocks, or None."""
    short = version == SHORT_FOCUS_VERSION
    block_size = 20 if short else 40
    limits = (block_size * 2, block_size * 2 + (12 if short else 20), 64 if short else 130 if version == RESEARCH_FOCUS_VERSION else 116)
    if not isinstance(events, list) or len(events) not in (0, *limits):
        return None
    blocks = [events[:limits[0]], events[limits[0]:limits[1]], events[limits[1]:]]
    for name, block in zip(("saat", "flanker", "card_sort"), blocks):
        for index, event in enumerate(block):
            if (not isinstance(event, dict) or event.get("trial_valid") is not True
                    or event.get("is_scored") is not True or event.get("task_name") != name
                    or type(event.get("trial_index")) is not int
                    or event["trial_index"] != 1 + (index % block_size if name == "saat" else index)):
                return None
        if name == "saat" and block:
            for offset, (condition, targets) in enumerate((("sustained_attention", 14 if short else 28),
                                                           ("inhibitory_control", 6 if short else 12))):
                trials = block[offset*block_size:(offset+1)*block_size]
                if any(event.get("condition") != condition or event.get("stimulus_position") not in ("upper", "lower")
                       for event in trials) or sum(event["stimulus_position"] == "upper" for event in trials) != targets:
                    return None
    if short and blocks[1]:
        for condition in ("congruent", "incongruent"):
            for direction in ("left", "right"):
                if sum(event.get("condition") == condition and event.get("target_direction") == direction
                       for event in blocks[1]) != 3:
                    return None
    if short and blocks[2]:
        rules = [event.get("current_rule") for event in blocks[2]]
        if rules.count("shape") != 6 or rules.count("color") != 6:
            return None
        if any(event.get("trial_type") != ("initial" if index == 0 else "repeat" if rules[index-1] == rules[index] else "switch")
               for index, event in enumerate(blocks[2])):
            return None
        if sum(rules[index-1] != rules[index] for index in range(1, 12)) not in (5, 6):
            return None
    return sum(bool(block) for block in blocks)


def complete_tasks(data, version=None):
    events = data.get("events") or []
    if not isinstance(events, list):
        return False
    if version in (FOCUS_VERSION, *LIVE_FOCUS_VERSIONS):
        return focus_completed_tasks(events, version) == 3
    for name, expected in (("flanker", 20), ("card_sort", (16, 30))):
        indices = [event.get("trial_index") for event in events if isinstance(event, dict) and
                   event.get("task_name") == name and event.get("is_scored") is True and not event.get("is_practice")]
        expected_count = len(indices) if isinstance(expected, tuple) and len(indices) in expected else expected
        if len(indices) != expected_count or any(type(index) is not int for index in indices) or set(indices) != set(range(1, expected_count + 1)):
            return False
    return True


def readiness(conn, session_id, owner):
    missing, _ = assessment_inputs(conn, session_id, owner)
    return {"session_id": session_id, "ready": not missing, "descriptive_ready": not missing,
            "model_available": False, "missing_requirements": missing,
            "message": "Complete the remaining inputs." if missing else "Your session is ready for a report."}


def submit_job(session_id, owner):
    with closing(db()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        missing, snapshot = assessment_inputs(conn, session_id, owner)
        if conn.execute("SELECT 1 FROM assessment_sessions WHERE session_id=? AND analysis_type='multimodal'", (session_id,)).fetchone():
            raise HTTPException(409, "This workflow requires verified AMFN inputs and inference.")
        if missing:
            raise HTTPException(409, "Complete these steps before running analysis: " + ", ".join(missing) + ".")
        encoded = json.dumps(snapshot, sort_keys=True)
        fingerprint = hashlib.sha256((VERSION + encoded).encode()).hexdigest()
        job_id = str(uuid.uuid4())
        conn.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,email_status)
            VALUES(?,?,?,?,?,?,'disabled') ON CONFLICT(session_id,fingerprint) DO UPDATE SET status='queued',error=NULL
            WHERE report_jobs.status='failed'""",
            (job_id, session_id, owner, fingerprint, encoded, datetime.now(timezone.utc).isoformat()))
        job = conn.execute("SELECT * FROM report_jobs WHERE session_id=? AND fingerprint=?", (session_id, fingerprint)).fetchone()
        conn.commit()
    _wake.set()
    return public_job(job)


def recording_preview(modality, asset, *, interactive=False):
    root = Path(os.getenv("ATTENDX_UPLOAD_DIR", Path(__file__).with_name("uploads")))
    path = root / asset["storage_path"]
    part = {"filename": asset["original_filename"], "metadata": json.loads(asset["validation_details_json"] or "{}"),
            "size_bytes": asset["size_bytes"], "validation_status": asset["validation_status"]}
    if asset["validation_status"] != "passed":
        return part
    try:
        if modality == "mri":
            part["intensity_preview"] = nifti_intensity_preview(path, include_stack=interactive)
        elif path.suffix == ".edf":
            part["timeline"] = edf_timeline_preview(path)
        elif path.suffix in (".set", ".mat"):
            part["timeline"] = matlab_eeg_timeline_preview(path)
    except (ValueError, EOFError, OSError, IndexError, ZeroDivisionError, OverflowError, struct.error):
        part["preview_status"] = "unavailable"
    return part


def build_report(snapshot):
    report = {key:snapshot[key] for key in ("participant_id","session_id","session_date","behavioral")}
    report.update(report_type="descriptive_session", simulated=False, inference_status="unavailable",
                  interpretation="The report summarizes available recording previews and exploratory task measurements from this session.",
                  adhd_interpretation="No classifier score was generated for this session.")
    for modality, asset in snapshot["assets"].items():
        report[modality] = recording_preview(modality, asset)
    return report


def public_app_url():
    base = os.getenv("ATTENDX_PUBLIC_APP_URL", "").strip().rstrip("/")
    try:
        parsed = urlsplit(base)
    except ValueError:
        return None
    if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.query and not parsed.fragment:
        return base
    return None


def report_email(address, report_id, pdf=None):
    return report_notification(public_app_url(), address, report_id, pdf=pdf)


class ReportMailSizeLimit(ValueError):
    """Canonical documents exist but are too large for email."""


def report_mail_pdf(conn, report_id, owner):
    from pdf_delivery import saved_report_pdf

    pdf = saved_report_pdf(conn, report_id, owner, render_pdf)
    if not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-"):
        raise ValueError("Invalid report PDF.")
    return pdf


def report_mail_attachments(conn, report_id, owner):
    from pdf_delivery import associated_cognitive_document

    combined = report_mail_pdf(conn, report_id, owner)
    state, cognitive = associated_cognitive_document(conn, report_id, owner, prepare=True)
    if state != "ready":
        raise ValueError("Associated cognitive report PDF unavailable.")
    if isinstance(cognitive, bytes) and cognitive.startswith(b"%PDF-") and len(combined) + len(cognitive) > 4_000_000:
        raise ReportMailSizeLimit("Canonical report attachments exceed the email size limit.")
    validated_pdfs((combined, cognitive), maximum_bytes=4_000_000)
    return ((MULTIMODAL_FILENAME, combined), (COGNITIVE_FILENAME, cognitive))


def run_next():
    from model3_intake import MODEL_VERSION
    from scientific_worker import ScientificFailure, ScientificInterrupted, run_scientific

    now = time.time()
    lease = now + 300
    with closing(db()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        job = conn.execute("""SELECT j.* FROM report_jobs j WHERE j.kind<>'cognitive_mail' AND (j.status='queued' OR (j.status='running' AND j.lease_until<=?))
            AND (j.kind<>'multimodal' OR NOT EXISTS (
                SELECT 1 FROM report_jobs active WHERE active.kind='multimodal'
                AND active.status='running' AND active.lease_until>?
            )) ORDER BY j.created_at LIMIT 1""", (now, now)).fetchone()
        if job:
            conn.execute("UPDATE report_jobs SET status='running',phase='validating',lease_until=? WHERE job_id=?",
                         (lease, job["job_id"]))
            record_start(conn, job["job_id"], now)
        conn.commit()
    if job is None:
        return False
    is_model = job["kind"] == "multimodal"
    model_version = MODEL_VERSION if is_model else VERSION

    current_phase = "validating"

    def heartbeat(phase):
        nonlocal lease, current_phase
        for attempt in range(3):
            current = time.time()
            if current >= lease:
                return False
            next_lease = current + 300
            try:
                with closing(db()) as conn, conn:
                    claimed = conn.execute("""UPDATE report_jobs SET lease_until=?, phase=?
                        WHERE job_id=? AND status='running' AND lease_until=? AND lease_until>?""",
                        (next_lease, phase, job["job_id"], lease, current)).rowcount
                    if claimed and current_phase != phase:
                        record_phase(conn, job["job_id"], current)
                if claimed:
                    lease = next_lease
                    current_phase = phase
                return bool(claimed)
            except (sqlite3.OperationalError, sqlite3.ProgrammingError):
                # A lost response might mean the UPDATE committed. Reconcile using
                # a fresh stream before attempting another compare-and-swap.
                log.warning("ATTENDX_REPORT_HEARTBEAT_RECONNECT attempt=%s", attempt + 1)
                with closing(db()) as conn:
                    state = conn.execute("SELECT status,lease_until FROM report_jobs WHERE job_id=?",
                                         (job["job_id"],)).fetchone()
                if not state or state["status"] != "running":
                    return False
                if state["lease_until"] == next_lease:
                    lease = next_lease
                    current_phase = phase
                    return True
                if state["lease_until"] != lease:
                    return False
                if attempt == 2:
                    raise
                time.sleep(0.25 * (attempt + 1))
        return False

    try:
        snapshot = json.loads(job["inputs_json"])
        if is_model and (snapshot.get("behavior_evidence") or {}).get("operator_reference") == "Authenticated owner attestation":
            raise ScientificFailure("Use a verified cognitive PDF or complete a new compatible assessment.")
        if is_model and snapshot.get("behavior",{}).get("score_provenance",{}).get("kind")=="browser_task_proxy_v1":
            model_version = MODEL_VERSION + "-experimental-demo"
        started_at = datetime.now(timezone.utc).isoformat()
        result = run_scientific(snapshot, heartbeat, _stop) if is_model else build_report(snapshot)
        if is_model and snapshot.get("behavior", {}).get("score_provenance", {}).get("source_mode") == "historical_hbn_participant_v1":
            note = "Original HBN cognitive measurements matched by participant ID. The model used the precise source age. Assessment date, acquisition age and same-visit association are unverified."
            result.setdefault("limitations", []).append(note)
            result.setdefault("cognition", {})["provenance"] = note
            result["behavior_score_provenance"] = snapshot["behavior"]["score_provenance"]
        encoded = json.dumps(result, separators=(",", ":"), allow_nan=False)
        report_id = str(uuid.uuid4())
        completed_at = datetime.now(timezone.utc).isoformat()
        with closing(db()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            claimed = conn.execute("""UPDATE report_jobs SET status='completed',phase='completed',report_id=?,
                email_status=CASE WHEN kind='multimodal' AND email_delivery IN ('secure_link','pdf_attachment') THEN 'pending' ELSE 'disabled' END
                WHERE job_id=? AND status='running' AND lease_until=? AND lease_until>?""",
                (report_id, job["job_id"], lease, time.time())).rowcount
            if claimed:
                if is_model and job["email_delivery"] == "pdf_attachment":
                    set_document_state(conn, job["job_id"], "preparing")
                values = (job["job_id"], job["owner_user_id"], snapshot["participant_id"], job["session_id"])
                conn.execute("""INSERT INTO analysis_runs(run_id,owner_user_id,participant_id,session_id,status,model_version,started_at,completed_at,result_json)
                    VALUES(?,?,?,?,'completed',?,?,?,?)""", (*values, model_version, started_at, completed_at, encoded))
                conn.execute("""INSERT INTO classification_reports(report_id,run_id,owner_user_id,participant_id,session_id,model_version,created_at,report_json)
                    VALUES(?,?,?,?,?,?,?,?)""", (report_id, *values, model_version, completed_at, encoded))
                conn.execute("UPDATE assessment_sessions SET status='completed',updated_at=? WHERE session_id=? AND owner_user_id=?",
                             (int(time.time()), job["session_id"], job["owner_user_id"]))
        if claimed and is_model:
            log.info("Saved research result for analysis %s at %s", job["session_id"], completed_at)
            _mail_wake.set()
    except ScientificInterrupted:
        with closing(db()) as conn, conn:
            changed = conn.execute("""UPDATE report_jobs SET status='queued',phase='queued',lease_until=0
                WHERE job_id=? AND status='running' AND lease_until=?""", (job["job_id"], lease)).rowcount
            if changed:
                record_interruption(conn, job["job_id"], time.time())
        _mail_wake.set()
    except Exception as exc:
        if isinstance(exc, ScientificFailure):
            error = str(exc)
        else:
            log.exception("Report generation failed for job %s", job["job_id"])
            error = "Report generation failed. Request the session report again."
        with closing(db()) as conn, conn:
            conn.execute("""UPDATE report_jobs SET status='failed',error=?
                WHERE job_id=? AND status='running' AND lease_until=?""", (error, job["job_id"], lease))
        _mail_wake.set()
    return True


_COMPLETION_RECIPIENT = """SELECT u.email,j.owner_user_id,j.session_id,j.inputs_json,
    s.consent_data_json,m.email_delivery AS intake_delivery FROM report_jobs j
    JOIN users u ON u.user_id=j.owner_user_id AND u.email_verified=1
    JOIN multimodal_intake m ON m.session_id=j.session_id AND m.email_delivery IN ('secure_link','pdf_attachment')
    JOIN assessment_sessions s ON s.session_id=j.session_id AND s.owner_user_id=j.owner_user_id
        AND s.consent_status='acknowledged' AND s.status<>'cancelled'
    WHERE j.job_id=? AND j.status='completed' AND j.email_status=? AND j.next_email_at=?"""


def _mail_allowed(conn, current, expected_email):
    return (current and current["email"] == expected_email
            and email_preference_enabled(current["consent_data_json"])
            and account_email_enabled(conn, current["owner_user_id"]))


def multimodal_attachment_eligible(current):
    return current["intake_delivery"] == "pdf_attachment" and report_attachment_authorized(current["consent_data_json"],
        owner=current["owner_user_id"], session_id=current["session_id"],
        recipient=current["email"], inputs=current["inputs_json"])


def _claim_document_work(conn, now, lease):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        retire_expired_delivery(conn, "multimodal", now)
        row = conn.execute("""SELECT j.job_id,j.email_attempts,j.email_delivery,j.owner_user_id,r.report_id,u.email,
                COALESCE(p.document_attempts,0) AS document_attempts
            FROM report_jobs j JOIN classification_reports r ON r.report_id=j.report_id
                AND r.owner_user_id=j.owner_user_id AND r.session_id=j.session_id AND r.model_version<>?
            JOIN analysis_runs a ON a.run_id=r.run_id AND a.status='completed'
                AND a.owner_user_id=r.owner_user_id AND a.session_id=r.session_id
            JOIN assessment_sessions s ON s.session_id=j.session_id AND s.owner_user_id=j.owner_user_id
                AND s.consent_status='acknowledged' AND s.status<>'cancelled'
            JOIN multimodal_intake m ON m.session_id=j.session_id AND m.email_delivery IN ('secure_link','pdf_attachment')
            JOIN users u ON u.user_id=j.owner_user_id AND u.email_verified=1
            LEFT JOIN report_job_progress p ON p.job_id=j.job_id
            WHERE j.kind='multimodal' AND j.email_delivery IN ('secure_link','pdf_attachment')
                AND j.status='completed' AND j.email_status='pending' AND j.next_email_at<=?
            ORDER BY j.created_at LIMIT 1""", (VERSION, now)).fetchone()
        if row:
            # Preparation runs before the provider, so a crash can retry safely.
            conn.execute("UPDATE report_jobs SET next_email_at=? WHERE job_id=?", (lease,row["job_id"]))
        return row


def _resolve_document_claim(conn, row, lease, status, *, delay=0, documents=None, attempts=None):
    with conn:
        claimed = conn.execute("""UPDATE report_jobs SET email_status=?,next_email_at=?
            WHERE job_id=? AND email_status='pending' AND next_email_at=?""",
            (status,time.time()+delay,row["job_id"],lease)).rowcount
        if claimed and documents:
            set_document_state(conn, row["job_id"], documents, attempts=attempts)
            if attempts and attempts >= PDF_NOTICE_ATTEMPT:
                enqueue_notice(conn, row["job_id"], "documents")


def _document_failure(conn, row, lease):
    attempts = row["document_attempts"] + 1
    exhausted = attempts > len(PDF_RETRY_DELAYS)
    _resolve_document_claim(conn, row, lease, "failed" if exhausted else "pending",
        delay=0 if exhausted else PDF_RETRY_DELAYS[attempts-1],
        documents="unavailable" if exhausted else "preparing", attempts=attempts)


def _deliver_next(connection, *, sender=None):
    sender = sender or send_email
    now = time.time()
    lease = now + 180
    with connection() as conn:
        row = _claim_document_work(conn, now, lease)
    if not row:
        return False
    with connection() as conn:
        current = conn.execute(_COMPLETION_RECIPIENT,
                               (row["job_id"],"pending",lease)).fetchone()
        if not _mail_allowed(conn, current, row["email"]):
            _resolve_document_claim(conn, row, lease, "disabled")
            return True
    attachments = ()
    over_size = False
    if row["email_delivery"] == "pdf_attachment" and multimodal_attachment_eligible(current):
        try:
            with connection() as conn:
                with conn:
                    if conn.execute("""SELECT 1 FROM report_jobs WHERE job_id=?
                            AND email_status='pending' AND next_email_at=?""",(row["job_id"],lease)).fetchone():
                        set_document_state(conn,row["job_id"],"preparing")
                attachments = report_mail_attachments(conn, row["report_id"], row["owner_user_id"])
        except ReportMailSizeLimit:
            over_size = True
        except Exception as exc:
            log.warning("AttenDx report PDF preparation deferred (%s)", type(exc).__name__)
            with connection() as conn:
                _document_failure(conn, row, lease)
            return True
    base = public_app_url()
    if not base:
        with connection() as conn:
            _resolve_document_claim(conn, row, lease, "failed")
        return True
    with connection() as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        latest = conn.execute(_COMPLETION_RECIPIENT,
                              (row["job_id"],"pending",lease)).fetchone()
        if not _mail_allowed(conn, latest, row["email"]):
            _resolve_document_claim(conn, row, lease, "disabled")
            return True
        if time.time() >= lease:
            return True
        attach = not over_size and row["email_delivery"] == "pdf_attachment" and multimodal_attachment_eligible(latest)
        if attach and not attachments:
            # Authorization changed while waiting; prepare again before sending.
            _resolve_document_claim(conn, row, lease, "pending")
            return True
        message = report_notification(base, latest["email"], row["report_id"],
                                      attachments=attachments if attach else ())
        send_lease = time.time() + 180
        claimed = conn.execute("""UPDATE report_jobs SET email_status='sending',
            email_attempts=email_attempts+1,next_email_at=?
            WHERE job_id=? AND email_status='pending' AND next_email_at=?""",
            (send_lease,row["job_id"],lease)).rowcount
        if not claimed:
            return True
        if attachments or over_size:
            set_document_state(conn,row["job_id"],"ready")
    status = "disabled"
    sent_mode = None
    try:
        # Verify again after the durable provider claim, just before sending.
        with connection() as conn:
            final = conn.execute(_COMPLETION_RECIPIENT,
                                 (row["job_id"],"sending",send_lease)).fetchone()
            allowed = _mail_allowed(conn, final, latest["email"])
        if allowed and time.time() < send_lease:
            if attach and not multimodal_attachment_eligible(final):
                attach = False
                message = report_notification(base, final["email"], row["report_id"])
            sender(message)
            status = "sent"
            sent_mode = "pdf_attachment" if attach else "secure_link"
    except DeliveryUncertain:
        status = "delivery_uncertain"
    except Exception as exc:
        log.warning("AttenDx report email attempt failed (%s)",type(exc).__name__)
        status = "failed" if row["email_attempts"] >= 2 else "pending"
    retry_delay = 30 if row["email_attempts"] == 0 else 120
    with connection() as conn, conn:
        changed = conn.execute("""UPDATE report_jobs SET email_status=?,next_email_at=?,email_delivery=COALESCE(?,email_delivery)
            WHERE job_id=? AND email_status='sending' AND next_email_at=?""",
            (status,time.time()+retry_delay,sent_mode,row["job_id"],send_lease)).rowcount
        if changed and status == "sent":
            set_document_state(conn,row["job_id"],"ready" if attachments or over_size else "unknown",
                               attachment_count=len(attachments) if attach else 0)
    return True


def deliver_next(conn=None, *, sender=None):
    """Complete one independent queue operation; tests may supply a SQLite connection."""
    return _deliver_next((lambda: nullcontext(conn)) if conn is not None else (lambda: closing(db())), sender=sender)


def _email_work_iteration(deliver_cognitive_next):
    def deliver_status():
        with closing(db()) as conn:
            return deliver_notice_next(conn, public_app_url(), send_email)

    worked = False
    for operation in (deliver_cognitive_next, deliver_next, deliver_status):
        try:
            worked = operation() or worked
        except Exception as exc:
            # A transient failure in one queue must not hold up either of the others.
            log.warning("AttenDx email queue operation failed (%s)", type(exc).__name__)
    return worked


def wake_worker():
    _wake.set()
    _mail_wake.set()


def email_worker_running():
    return bool(_mail_worker and _mail_worker.is_alive())


def _serve(science):
    wake = _wake if science else _mail_wake
    # Each worker needs its own context and short-lived remote connections.
    from turso_adapter import Connection, probe_factory
    from model3_intake import infrastructure_blocker
    scope = probe_factory.set(Connection)
    try:
        _work_loop(science, wake, infrastructure_blocker)
    finally:
        probe_factory.reset(scope)


def _work_loop(science, wake, infrastructure_blocker):
    from cognitive_mail import deliver_cognitive_next
    while not _stop.is_set():
        wake.clear()
        try:
            if science:
                worked = not infrastructure_blocker() and run_next()
            else:
                worked = _email_work_iteration(deliver_cognitive_next)
            if worked:
                continue
        except Exception as exc:
            log.warning("Report queue iteration failed (%s)", type(exc).__name__)
        wake.wait(timeout=5)


def start_worker():
    global _worker, _mail_worker
    db().close()
    _stop.clear()
    if not _worker or not _worker.is_alive():
        _worker = threading.Thread(target=_serve, args=(True,), name="attendx-reports", daemon=True)
        _worker.start()
    if not email_worker_running():
        _mail_worker = threading.Thread(target=_serve, args=(False,), name="attendx-report-email", daemon=True)
        _mail_worker.start()


def stop_worker():
    _stop.set()
    wake_worker()
    for worker in (_worker, _mail_worker):
        if worker:
            worker.join(timeout=2)
