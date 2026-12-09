"""Researcher-owned participant and assessment-session APIs."""
import sqlite3
import uuid
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import Response
from report_pdf import render_pdf
from pdf_delivery import associated_cognitive_document, cognitive_document_states, combined_pdf_projection, pdf_headers, saved_cognitive_pdf, saved_report_pdf
from pydantic import BaseModel, Field

from auth import db, user_from_token
from model3_intake import scientific_inputs

from report_jobs import VERSION, complete_tasks, public_job, readiness, recording_preview, submit_job

router = APIRouter(tags=["participants and sessions"])


def current_user(authorization: str | None):
    scheme, _, token = (authorization or "").partition(" ")
    user = user_from_token(token) if scheme.lower() == "bearer" and token else None
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to manage participants and assessment sessions.")
    return user


class ParticipantCreate(BaseModel):
    pass


class SessionCreate(BaseModel):
    participant_id: str = Field(min_length=5, max_length=32)


class AnalysisCreate(BaseModel):
    analysis_type: str = Field(pattern="^(multimodal|cognitive)$")
    cognitive_acknowledged: bool = False
    auto_report_email: bool = True
    pdf_email_authorized: bool = False
    cognitive_age: float | None = Field(default=None, ge=5, le=120, allow_inf_nan=False)
    guardian_acknowledged: bool = False
    child_assent: bool = False
    authorized_use: bool = False


class ConsentRecord(BaseModel):
    age_group: str = Field(pattern=r"^(adult|minor)$")
    adult_acknowledged: bool = False
    guardian_acknowledged: bool = False
    child_assent: str | None = Field(default=None, pattern=r"^(yes|no)$")


def participant_id_exists(conn, participant_id: str) -> bool:
    return conn.execute("SELECT 1 FROM participants WHERE participant_id=?", (participant_id,)).fetchone() is not None


def session_summary(conn, session_id: str, user_id: str, *, attempt=None):
    session = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=? AND owner_user_id=?", (session_id, user_id)).fetchone()
    if not session:
        raise HTTPException(status_code=404, detail="Assessment session was not found.")
    assets = conn.execute("SELECT asset_id,modality,original_filename,size_bytes,uploaded_at,upload_status,validation_status,processing_status,validation_details_json FROM uploaded_assets WHERE session_id=? AND owner_user_id=? ORDER BY uploaded_at", (session_id, user_id)).fetchall()
    if attempt is None:
        behavior = conn.execute("SELECT session_id AS attempt_id,status,task_version,completed_at,payload_json FROM behavioral_sessions WHERE assessment_session_id=? AND owner_user_id=? AND participant_id=? ORDER BY (status='completed') DESC,created_at DESC,rowid DESC LIMIT 1", (session_id, user_id, session["participant_id"])).fetchone()
    else:
        from cognitive_reuse import ATTEMPT
        if (not ATTEMPT.fullmatch(attempt) or session["analysis_type"] != "cognitive"
                or session["status"] == "cancelled" or session["consent_status"] != "acknowledged"):
            raise HTTPException(404, "Cognitive report was not found.")
        behavior = conn.execute("""SELECT session_id AS attempt_id,status,task_version,completed_at,payload_json FROM behavioral_sessions
            WHERE session_id=? AND assessment_session_id=? AND owner_user_id=? AND participant_id=?
            AND status='completed' AND completed_at IS NOT NULL""",
            (attempt, session_id, user_id, session["participant_id"])).fetchone()
        if not behavior or not complete_tasks(json.loads(behavior["payload_json"]), behavior["task_version"]):
            raise HTTPException(404, "Cognitive report was not found.")
    job = conn.execute("SELECT * FROM report_jobs WHERE session_id=? AND owner_user_id=? ORDER BY created_at DESC LIMIT 1", (session_id, user_id)).fetchone()
    return serialize_session(session, assets, behavior, public_job(job, conn))


def serialize_session(session, assets, behavior, job):
    behavioral_data = None
    if behavior:
        data = json.loads(behavior["payload_json"])
        feature_data = data.get("features") or {}
        task_summaries = data.get("task_summaries") or {}
        behavioral_data = {
            "attempt_id": behavior["attempt_id"] if "attempt_id" in behavior.keys() else None,
            "status": behavior["status"], "report_available": behavior["status"] == "completed" and bool(behavior["completed_at"]) and session["consent_status"] == "acknowledged" and complete_tasks(data, behavior["task_version"]), "task_version": behavior["task_version"], "completed_at": behavior["completed_at"],
            "focus": task_summaries.get("flanker"), "rule_shift": task_summaries.get("card_sort"),
            "events": data.get("events", []), "features": feature_data,
            "saat": task_summaries.get("saat"),
        }
    return {
        "session_id": session["session_id"], "participant_id": session["participant_id"], "analysis_type": session["analysis_type"],
        "session_date": session["session_date"], "status": session["status"],
        "created_at": session["created_at"], "updated_at": session["updated_at"],
        "consent_status": session["consent_status"], "consent_recorded_at": session["consent_recorded_at"],
        "consent": json.loads(session["consent_data_json"]) if session["consent_data_json"] else None,
        "analysis_job": job,
        "assets": [{**{key: value for key, value in dict(asset).items() if key != "session_id"}, "validation_details": json.loads(asset["validation_details_json"]) if asset["validation_details_json"] else None} for asset in assets], "behavioral": behavioral_data,
    }


@router.post("/api/participants")
def create_participant(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        for _ in range(10):
            participant_id = "PT-" + uuid.uuid4().hex[:6].upper()
            try:
                conn.execute("INSERT INTO participants (participant_id,owner_user_id,created_at) VALUES (?,?,strftime('%s','now'))", (participant_id, user["user_id"]))
                conn.commit()
                return {"participant_id": participant_id, "created_at": datetime.now(timezone.utc).isoformat(), "session_count": 0}
            except sqlite3.IntegrityError:
                conn.rollback()
        raise HTTPException(status_code=503, detail="Could not generate a unique participant ID. Please try again.")
    finally:
        conn.close()


@router.get("/api/participants")
def list_participants(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        rows = conn.execute("""SELECT p.participant_id,p.created_at,
            COUNT(s.session_id) AS session_count,MAX(s.session_date) AS latest_session_date
            FROM participants p LEFT JOIN assessment_sessions s ON s.participant_id=p.participant_id AND s.owner_user_id=p.owner_user_id
            WHERE p.owner_user_id=? GROUP BY p.participant_id ORDER BY p.created_at DESC""", (user["user_id"],)).fetchall()
        return [{"participant_id": row["participant_id"], "created_at": row["created_at"], "session_count": row["session_count"], "latest_session_date": row["latest_session_date"]} for row in rows]
    finally:
        conn.close()


@router.post("/api/assessment-sessions")
def create_assessment_session(request: SessionCreate, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        participant = conn.execute("SELECT participant_id FROM participants WHERE participant_id=? AND owner_user_id=?", (request.participant_id, user["user_id"])).fetchone()
        if not participant:
            raise HTTPException(status_code=404, detail="Participant was not found in this account.")
        now = datetime.now(timezone.utc).isoformat()
        profile = conn.execute("SELECT participant_id,workspace_role FROM guided_profiles WHERE owner_user_id=?", (user["user_id"],)).fetchone()
        own_session = bool(profile and profile["workspace_role"] == "personal" and profile["participant_id"] == request.participant_id)
        consent_status = "acknowledged" if own_session else "pending"
        consent_date = now if own_session else None
        consent_json = json.dumps({"consent_version": "account-terms-v1", "age_group": "adult", "adult_acknowledged": True}) if own_session else None
        for _ in range(10):
            session_id = "AS-" + uuid.uuid4().hex[:12].upper()
            try:
                conn.execute("INSERT INTO assessment_sessions (session_id,participant_id,owner_user_id,session_date,status,created_at,updated_at,consent_status,consent_recorded_at,consent_data_json) VALUES (?,?,?,?,?,?,?,?,?,?)", (session_id, request.participant_id, user["user_id"], now, "in_progress", int(datetime.now(timezone.utc).timestamp()), int(datetime.now(timezone.utc).timestamp()), consent_status, consent_date, consent_json))
                conn.commit()
                return session_summary(conn, session_id, user["user_id"])
            except sqlite3.IntegrityError:
                conn.rollback()
        raise HTTPException(status_code=503, detail="Could not generate a unique assessment session ID. Please try again.")
    finally:
        conn.close()


@router.post("/api/workspace-analyses", status_code=201)
def create_workspace_analysis(request: AnalysisCreate, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    minor = request.analysis_type == "cognitive" and request.cognitive_age is not None and request.cognitive_age < 18
    if minor and not (request.cognitive_acknowledged and request.guardian_acknowledged and request.child_assent and request.authorized_use):
        raise HTTPException(422, "Guardian permission, participant assent and authorized use are required.")
    analysis_id = "ADX-" + uuid.uuid4().hex[:16].upper()
    participant_id = "PT-" + uuid.uuid4().hex[:16].upper()
    now = datetime.now(timezone.utc)
    timestamp = int(now.timestamp())
    conn = db()
    try:
        with conn:
            conn.execute("INSERT INTO participants (participant_id,owner_user_id,created_at) VALUES (?,?,?)",
                         (participant_id, owner, timestamp))
            conn.execute("""INSERT INTO assessment_sessions
                (session_id,participant_id,owner_user_id,session_date,created_at,updated_at,analysis_type)
                VALUES (?,?,?,?,?,?,?)""",
                (analysis_id, participant_id, owner, now.isoformat(), timestamp, timestamp, request.analysis_type))
            if request.analysis_type == "cognitive" and request.cognitive_acknowledged:
                permission = {"age_group": "adult", "adult_acknowledged": True,
                              "consent_version": "attendx-focus-adult-v1",
                              "auto_report_email": request.auto_report_email}
                if minor:
                    permission = {"consent_version":"attendx-focus-minor-v1", "age_group":"minor", "adult_acknowledged":False,
                                  "guardian_acknowledged":True, "child_assent":"yes", "authorized_use":True,
                                  "cognitive_age":request.cognitive_age, "auto_report_email":request.auto_report_email}
                elif request.cognitive_age is not None:
                    permission.update(consent_version="attendx-focus-self-v2", cognitive_age=request.cognitive_age)
                from mail_delivery import record_pdf_email_authorization
                record_pdf_email_authorization(conn, permission, owner=owner, session_id=analysis_id,
                    requested=request.pdf_email_authorized, first_party=request.cognitive_age is not None and not minor)
                conn.execute("""UPDATE assessment_sessions SET consent_status='acknowledged',
                    consent_recorded_at=?,consent_data_json=? WHERE session_id=? AND owner_user_id=?""",
                    (now.isoformat(), json.dumps(permission), analysis_id, owner))
        return session_summary(conn, analysis_id, owner)
    finally:
        conn.close()


@router.get("/api/assessment-sessions/{session_id}/cognitive-pdf")
def download_cognitive_pdf(session_id: str, authorization: str | None = Header(default=None),
                           preview: bool = False, attempt: str | None = None):
    from cognitive_reuse import ATTEMPT
    owner = current_user(authorization)["user_id"]
    if attempt is not None and not ATTEMPT.fullmatch(attempt):
        raise HTTPException(404, "Cognitive report was not found.")
    conn = db()
    try:
        pdf = saved_cognitive_pdf(conn, session_id, owner, attempt_id=attempt)
        if pdf is None:
            raise HTTPException(404, "Cognitive report was not found.")
        return Response(pdf, media_type="application/pdf",
                        headers=pdf_headers("AttenDx-cognitive-report.pdf", preview))
    finally:
        conn.close()


@router.get("/api/assessment-sessions")
def list_assessment_sessions(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        return session_summaries(conn, user["user_id"])
    finally:
        conn.close()


def session_summaries(conn, owner):
    sessions = conn.execute("""SELECT * FROM assessment_sessions WHERE owner_user_id=?
        ORDER BY session_date DESC""", (owner,)).fetchall()
    if not sessions:
        return []

    assets_by_session = {}
    for asset in conn.execute("""SELECT a.session_id,a.asset_id,a.modality,a.original_filename,a.size_bytes,
        a.uploaded_at,a.upload_status,a.validation_status,a.processing_status,a.validation_details_json
        FROM uploaded_assets a JOIN assessment_sessions s USING (session_id,owner_user_id)
        WHERE a.owner_user_id=? ORDER BY a.uploaded_at""", (owner,)).fetchall():
        assets_by_session.setdefault(asset["session_id"], []).append(asset)

    behavior_by_session = {row["assessment_session_id"]: row for row in conn.execute("""
        SELECT assessment_session_id,attempt_id,status,task_version,completed_at,payload_json FROM (
            SELECT b.assessment_session_id,b.session_id AS attempt_id,b.status,b.task_version,b.completed_at,b.payload_json,
                ROW_NUMBER() OVER (PARTITION BY b.assessment_session_id
                    ORDER BY (b.status='completed') DESC,b.created_at DESC,b.rowid DESC) AS position
            FROM behavioral_sessions b JOIN assessment_sessions s ON s.session_id=b.assessment_session_id
              AND s.owner_user_id=b.owner_user_id AND s.participant_id=b.participant_id
            WHERE b.owner_user_id=?
        ) AS ranked WHERE position=1
        """, (owner,)).fetchall()}

    jobs_by_session = {}
    for job in conn.execute("""SELECT j.*, p.document_status, p.attachment_count AS email_attachment_count,
        p.queued_at, p.phase_started_at, p.interrupted_at, EXISTS (
        SELECT 1 FROM classification_reports r
        JOIN analysis_runs a ON a.run_id=r.run_id AND a.status='completed'
        WHERE r.report_id=j.report_id AND r.owner_user_id=j.owner_user_id
            AND r.session_id=j.session_id AND r.model_version<>?
    ) AS saved_report_available
    FROM (
        SELECT job_id,session_id,owner_user_id,kind,phase,status,report_id,email_status,email_delivery,error,lease_until,created_at,
            ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY created_at DESC,rowid ASC) AS position
        FROM report_jobs WHERE owner_user_id=?
    ) j LEFT JOIN report_job_progress p ON p.job_id=j.job_id WHERE j.position=1""", (VERSION, owner)).fetchall():
        jobs_by_session[job["session_id"]] = public_job(job, report_available=bool(job["saved_report_available"]))

    return [serialize_session(session, assets_by_session.get(session["session_id"], ()),
                              behavior_by_session.get(session["session_id"]), jobs_by_session.get(session["session_id"]))
            for session in sessions]


@router.get("/api/assessment-sessions/{session_id}")
def get_assessment_session(session_id: str, authorization: str | None = Header(default=None), attempt: str | None = None):
    user = current_user(authorization)
    conn = db()
    try:
        return session_summary(conn, session_id, user["user_id"], attempt=attempt)
    finally:
        conn.close()


@router.post("/api/assessment-sessions/{session_id}/consent")
def record_session_consent(session_id: str, request: ConsentRecord, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    if request.age_group == "adult":
        acknowledged = request.adult_acknowledged
        consent_status = "acknowledged" if acknowledged else "pending"
    else:
        if request.child_assent == "no":
            consent_status = "declined"
            acknowledged = False
        else:
            acknowledged = request.guardian_acknowledged and request.child_assent == "yes"
            consent_status = "acknowledged" if acknowledged else "pending"
    conn = db()
    try:
        session = conn.execute("SELECT analysis_type FROM assessment_sessions WHERE session_id=? AND owner_user_id=?", (session_id, user["user_id"])).fetchone()
        if not session:
            raise HTTPException(status_code=404, detail="Assessment session was not found.")
        if session["analysis_type"] == "multimodal":
            raise HTTPException(409, "Record permission in the Multimodal analysis workspace.")
        recorded_at = datetime.now(timezone.utc).isoformat() if consent_status in {"acknowledged", "declined"} else None
        data = {"consent_version": "attendx-participant-info-v1", "age_group": request.age_group, "adult_acknowledged": request.adult_acknowledged, "guardian_acknowledged": request.guardian_acknowledged, "child_assent": request.child_assent}
        conn.execute("UPDATE assessment_sessions SET consent_status=?,consent_recorded_at=?,consent_data_json=?,updated_at=? WHERE session_id=? AND owner_user_id=?", (consent_status, recorded_at, json.dumps(data), int(datetime.now(timezone.utc).timestamp()), session_id, user["user_id"]))
        conn.commit()
        if consent_status == "declined":
            return {"session_id": session_id, "consent_status": "declined", "continue_allowed": False, "message": "The participant declined. This assessment will not continue."}
        if not acknowledged:
            raise HTTPException(status_code=400, detail="Required participant acknowledgement is incomplete.")
        return {"session_id": session_id, "consent_status": consent_status, "consent_recorded_at": recorded_at, "continue_allowed": True}
    finally:
        conn.close()


@router.get("/api/assessment-sessions/{session_id}/recordings/{asset_id}/preview")
def get_recording_preview(session_id: str, asset_id: str, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        row = conn.execute("""SELECT modality, original_filename, storage_path, validation_details_json, size_bytes, validation_status
            FROM uploaded_assets WHERE asset_id=? AND session_id=? AND owner_user_id=? AND upload_status='uploaded'""",
            (asset_id, session_id, user["user_id"])).fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(404, "Recording was not found in this session.")
    return recording_preview(row["modality"], row, interactive=True)


@router.get("/api/assessment-sessions/{session_id}/readiness")
def get_analysis_readiness(session_id: str, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        session = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=? AND owner_user_id=?",
                               (session_id, user["user_id"])).fetchone()
        if session and session["analysis_type"] == "multimodal":
            blockers, _, _, _ = scientific_inputs(conn, session)
            return {"session_id": session_id, "ready": not blockers and session["status"] not in ("completed", "cancelled"),
                    "descriptive_ready": False, "model_available": not blockers, "missing_requirements": blockers,
                    "message": " ".join(blockers) if blockers else "The scientific inputs have been selected."}
        return readiness(conn, session_id, user["user_id"])
    finally:
        conn.close()


def cognitive_pdf_fields(state):
    return {"cognitive_pdf_available": state != "unavailable", "cognitive_pdf_status": state}


@router.get("/api/reports/{report_id}/cognitive-pdf")
def download_report_cognitive_pdf(report_id: str, authorization: str | None = Header(default=None),
                                  preview: bool = False):
    owner = current_user(authorization)["user_id"]
    conn = db()
    try:
        try:
            state, pdf = associated_cognitive_document(conn, report_id, owner, prepare=True)
        except Exception:
            # A rendering/storage failure does not change the scientific report.
            raise HTTPException(503, "The cognitive PDF is temporarily unavailable. Retry the download.") from None
        if state == "unavailable" or pdf is None:
            raise HTTPException(404, "The original cognitive document for this report is unavailable.")
        return Response(pdf, media_type="application/pdf",
                        headers=pdf_headers("AttenDx-cognitive-report.pdf", preview))
    finally:
        conn.close()


@router.get("/api/reports")
def list_classification_reports(authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        cached = combined_pdf_projection(conn)
        rows = conn.execute(f"""SELECT r.report_id,r.run_id,r.participant_id,r.session_id,r.model_version,r.created_at,j.email_status,j.email_delivery,
              p.document_status,p.attachment_count AS email_attachment_count,
              {cached} AS combined_pdf_cached
            FROM classification_reports r
            LEFT JOIN report_jobs j ON j.report_id=r.report_id AND j.owner_user_id=r.owner_user_id
            LEFT JOIN report_job_progress p ON p.job_id=j.job_id
            JOIN analysis_runs a ON a.run_id=r.run_id AND a.status='completed'
            WHERE r.owner_user_id=? ORDER BY r.created_at DESC""", (user["user_id"],)).fetchall()
        states = cognitive_document_states(conn, user["user_id"])
        return [{"id": row["report_id"], "report_id": row["report_id"], "run_id": row["run_id"], "participant_id": row["participant_id"], "assessment_id": row["session_id"], "model_version": row["model_version"], "created_at": row["created_at"], "status": "completed", "analysis_report": True, "pdf_available": True, "email_status": row["email_status"],
                 "email_delivery": row["email_delivery"], "document_status": row["document_status"],
                 "email_attachment_count": row["email_attachment_count"],
                 "combined_pdf_status": "ready" if row["combined_pdf_cached"] else "preparable",
                 **cognitive_pdf_fields(states.get(row["report_id"], "unavailable"))} for row in rows]
    finally:
        conn.close()


@router.post("/api/assessment-sessions/{session_id}/cognitive-email/retry")
def retry_cognitive_email(session_id: str, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    from cognitive_mail import retry_failed_cognitive_mail
    retry_failed_cognitive_mail(session_id, owner)
    return {"status": "pending"}


def enrich_original_nih_display(conn, row, report_id, report):
    """Display the original scores from this report's immutable, owner-scoped job.

    No scoring, database mutation, or inference rerun. Browser proxies and
    experimental NIH estimates are not original NIH measurements.
    """
    import math
    if (report.get("report_type") != "amfn_model3"
            or report.get("inference_status") != "completed"
            or report.get("simulated") is not False
            or report.get("experimental_demo") is True
            or (report.get("behavior_score_provenance") or {}).get("kind") != "original_hbn_nih7"
            or not report.get("behavior_source_id")):
        return report
    cog = report.get("cognition") or {}
    if not isinstance(cog, dict):
        return report
    # Retrieve only the completed job that generated this owned report.
    job = conn.execute("""SELECT inputs_json FROM report_jobs
        WHERE report_id=? AND owner_user_id=? AND session_id=?
        AND status='completed' AND kind='multimodal'""",
        (report_id, row["owner_user_id"], row["session_id"])).fetchone()
    if not job:
        return report
    try:
        snapshot = json.loads(job["inputs_json"])
        if (snapshot.get("session_id") != row["session_id"]
                or snapshot.get("behavior_source_id") != report["behavior_source_id"]
                or snapshot.get("participant_id") != report.get("participant_id")):
            return report
        if (snapshot.get("behavior_evidence") or {}).get("operator_reference") == "Authenticated owner attestation":
            provenance = "Owner-attested measurements. Original-source verification is unavailable."
            cognition = dict(cog)
            for task in ("focus", "flexibility"):
                if block := cognition.get(task):
                    metrics = [[f"Reported {name}" if name.startswith("NIH7 ") else name,
                                "Owner attestation" if name == "Source" else value]
                               for name, value in block.get("metrics", [])]
                    cognition[task] = {**block, "metrics": metrics}
            return {**report, "behavior_score_provenance": {"kind": "owner_attested_unverified"},
                    "cognition": {**cognition, "provenance": provenance},
                    "limitations": [*(report.get("limitations") or []), provenance]}
        if all((cog.get(task) or {}).get("metrics") for task in ("focus", "flexibility")):
            return report
        behavior = snapshot["behavior"]
        if (behavior.get("protocol") != "HBN_ACE_SAAT"
                or behavior.get("rt_representation") != "original_HBN_source"
                or (behavior.get("score_provenance") or {}).get("kind", "original_hbn_nih7") != "original_hbn_nih7"):
            return report
        scores = (behavior["NIH7_Flanker"], behavior["NIH7_Card"])
        if not all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in scores):
            return report
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return report
    # Render the release values as scores, never as percentages or invented trial data.
    cognition = dict(cog)
    for task, label, value in (("focus", "NIH7 Flanker score", scores[0]),
                               ("flexibility", "NIH7 Card Sort score", scores[1])):
        block = cognition.get(task) or {}
        if not block.get("metrics"):
            # Original score releases do not contain browser trial events.
            common = ["Accuracy", "Median correct reaction time", "Scored trials", "Omissions"]
            specific = (["Matching flankers", "Conflicting flankers", "Flanker reaction time difference"]
                        if task == "focus" else ["Accuracy after rule change", "Repeated rule accuracy",
                                                  "Rule change reaction time difference", "Perseverative responses"])
            metrics = [[label, str(value) if value % 1 else str(int(value))]]
            metrics.extend([[name, "Not recorded in source"] for name in common + specific])
            metrics.append(["Source", "Original HBN NIH Toolbox"])
            cognition[task] = {**block, "metrics": metrics}
    return {**report, "cognition": cognition}


@router.get("/api/reports/{report_id}/pdf")
def download_report_pdf(report_id: str, authorization: str | None = Header(default=None), preview: bool = False):
    owner = current_user(authorization)["user_id"]
    conn = db()
    try:
        try:
            pdf = saved_report_pdf(conn, report_id, owner, render_pdf)
        except Exception:
            raise HTTPException(503, "The multimodal PDF is temporarily unavailable. Retry the download.") from None
        if pdf is None:
            raise HTTPException(404, "Report not found.")
        return Response(pdf, media_type="application/pdf",
                        headers=pdf_headers("AttenDx-report.pdf", preview))
    finally:
        conn.close()


@router.get("/api/reports/{report_id}")
def get_classification_report(report_id: str, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        cached = combined_pdf_projection(conn)
        row = conn.execute(f"""SELECT r.report_id,r.run_id,r.owner_user_id,r.participant_id,r.session_id,r.model_version,r.created_at,r.report_json,j.job_id,j.email_status,j.email_delivery,
                p.document_status,p.attachment_count AS email_attachment_count,
                {cached} AS combined_pdf_cached
            FROM classification_reports r
            LEFT JOIN report_jobs j ON j.report_id=r.report_id AND j.owner_user_id=r.owner_user_id
            LEFT JOIN report_job_progress p ON p.job_id=j.job_id
            JOIN analysis_runs a ON a.run_id=r.run_id
            WHERE r.report_id=? AND r.owner_user_id=? AND a.status='completed'""", (report_id, user["user_id"])).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Analysis report was not found.")
        report = enrich_original_nih_display(conn, row, report_id, json.loads(row["report_json"]))
        report.pop("_visuals", None)
        return {"id": row["report_id"], "report_id": row["report_id"], "run_id": row["run_id"], "participant_id": row["participant_id"], "assessment_id": row["session_id"], "model_version": row["model_version"], "created_at": row["created_at"], "status": "completed", "analysis_report": True, "report": report, "job_id": row["job_id"], "email_status": row["email_status"],
                 "email_delivery": row["email_delivery"], "document_status": row["document_status"],
                 "email_attachment_count": row["email_attachment_count"],
                "combined_pdf_status": "ready" if row["combined_pdf_cached"] else "preparable",
                **cognitive_pdf_fields(cognitive_document_states(conn, user["user_id"], report_id).get(report_id, "unavailable"))}
    finally:
        conn.close()


@router.post("/api/analysis-sessions/{session_id}", status_code=202)
def run_multimodal_analysis(session_id: str, authorization: str | None = Header(default=None),
                            expected_source: str | None = None):
    from model3_intake import submit_scientific_job

    if expected_source is not None:
        from cognitive_reuse import ATTEMPT
        if not ATTEMPT.fullmatch(expected_source.removeprefix("browser-proxy-")):
            raise HTTPException(422, "Invalid cognitive source reference.")
    owner = current_user(authorization)["user_id"]
    if expected_source is None:
        return submit_scientific_job(session_id, owner)
    return submit_scientific_job(session_id, owner, expected_source=expected_source)


@router.post("/api/preview-sessions/{session_id}", status_code=202)
def create_session_report(session_id: str, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    return submit_job(session_id, user["user_id"])


@router.get("/api/analysis-jobs/{job_id}")
def get_job(job_id: str, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = db()
    try:
        job = conn.execute("SELECT * FROM report_jobs WHERE job_id=? AND owner_user_id=?", (job_id, user["user_id"])).fetchone()
        if not job:
            raise HTTPException(status_code=404, detail="Report request was not found.")
        return public_job(job, conn)
    finally:
        conn.close()
