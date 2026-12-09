"""Authorized intake for the frozen AMFN workflow."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import time
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, model_validator

from auth import account_email_enabled, db
from participants import current_user, session_summary
from mail_delivery import attachments_allowed, email_preference_enabled, record_pdf_email_authorization
from report_jobs import complete_tasks, public_app_url
from model3_intake import COGNITION_BLOCKER, recording_assets, scientific_inputs, select_source
from cognitive_reuse import PREFIX, decode_pdf, grant_browser_source, stored_browser_pdf, verify_browser_pdf, legacy_candidates, attest_legacy, CONFIRM_PREFIX
from compatible_pdf import attach_signed_pdf

router = APIRouter(prefix="/api/multimodal", tags=["multimodal"])
CONSENT_VERSION = "attendx-multimodal-permission-v1"
HISTORY_BLOCKER = "No saved cognitive assessments match these recordings. You can complete a new assessment or import a compatible PDF."
FILE_FORMATS = {"eeg": [".set"], "mri": [".nii", ".nii.gz"]}


class Details(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: Literal["self", "other"]
    age: float = Field(ge=0, le=120, allow_inf_nan=False)
    sex_male: Literal[0, 1]
    use: Literal["new", "existing", "unspecified"]
    adult_permission: bool = False
    auto_report_email: bool = True
    pdf_email_authorized: bool | None = None
    guardian_permission: bool = False
    assent: bool = False
    authorized_use: bool = False

    @model_validator(mode="after")
    def check_permission(self):
        if self.age < 18:
            if not (self.guardian_permission and self.assent):
                raise ValueError("Document guardian permission and participant assent before continuing.")
        elif not self.adult_permission:
            raise ValueError("Confirm that the participant gave permission.")
        if (self.subject == "other" or self.age < 18 or self.use == "existing") and not self.authorized_use:
            raise ValueError("Confirm authorized use under the applicable research procedure.")
        return self


class Delivery(BaseModel):
    mode: Literal["disabled", "secure_link", "pdf_attachment"]


def owned_session(conn, session_id, owner):
    session = conn.execute("""SELECT * FROM assessment_sessions WHERE session_id=? AND owner_user_id=?
        AND analysis_type='multimodal'""", (session_id, owner)).fetchone()
    if not session:
        raise HTTPException(404, "This multimodal analysis was not found.")
    return session


def intake(conn, session_id):
    return conn.execute("SELECT * FROM multimodal_intake WHERE session_id=?", (session_id,)).fetchone()


def ensure_editable(conn, session):
    if session["status"] == "cancelled":
        raise HTTPException(409, "This analysis was abandoned. Start a new analysis from Overview.")
    if session["status"] == "completed" or conn.execute(
        "SELECT 1 FROM report_jobs WHERE session_id=? AND status IN ('queued','running','completed')",
        (session["session_id"],),
    ).fetchone():
        raise HTTPException(409, "Inputs are locked for this analysis.")


def active_recordings(conn, session_id):
    return {row["modality"]: row["asset_id"] for row in conn.execute("""SELECT a.modality,a.asset_id FROM uploaded_assets a
        JOIN assessment_sessions s ON s.session_id=a.session_id AND s.owner_user_id=a.owner_user_id AND s.participant_id=a.participant_id
        WHERE a.session_id=? AND a.upload_status='uploaded' AND a.validation_status='passed'
        ORDER BY a.uploaded_at,a.rowid""", (session_id,))}


def history_items(conn, session, sources, legacy_rows):
    # Source IDs, not whole report payloads. The completed association comes
    # from immutable job snapshots, so repeated reuse does not duplicate cards.
    references = {}
    if sources:
        for row in conn.execute("""SELECT r.report_id,r.session_id,
            json_extract(j.inputs_json,'$.cognitive_pdf_reference.source_id') AS source_id
            FROM report_jobs j JOIN classification_reports r ON r.report_id=j.report_id
              AND r.run_id=j.job_id AND r.owner_user_id=j.owner_user_id AND r.session_id=j.session_id
            JOIN analysis_runs a ON a.run_id=r.run_id AND a.status='completed' AND a.owner_user_id=r.owner_user_id
            WHERE j.owner_user_id=? AND j.kind='multimodal' AND j.status='completed'
            ORDER BY r.created_at DESC,r.report_id""", (session["owner_user_id"],)):
            if row["source_id"]:
                references.setdefault(row["source_id"], []).append((row["report_id"], row["session_id"]))
    results = []
    for source in sources:
        origins = references.get(source["source_id"], [])
        if source.get("origin_id") == session["session_id"]:
            continue
        if source.get("source_kind") == "signed" and not origins:
            # New imports can be selected on this draft through the verifier.
            # History only offers imported evidence from completed assessments.
            continue
        try:
            age = json.loads(source["record_json"]).get("age")
        except (AttributeError, ValueError, TypeError):
            age = None
        results.append({
            "source_id": source["source_id"], "assessment_date": source["assessment_date"],
            "assessment_id": source.get("origin_id") or (origins[0][1] if origins else None),
            "source_kind": source.get("source_kind"), "source_category": source.get("source_category", "authorized_source"),
            "recorded_age": age, "compatibility": "eligible", "origin_report_ids": [pair[0] for pair in origins],
            "pdf_available": bool(source["issued_pdf_sha256"] or source.get("pdf_available")),
        })
    results.extend({
        "source_id": CONFIRM_PREFIX + legacy["session_id"], "assessment_date": legacy["completed_at"],
        "assessment_id": legacy["origin_id"], "source_kind": "browser", "source_category": "standalone",
        "recorded_age": None, "compatibility": "confirmation_required", "origin_report_ids": [],
        "pdf_available": False, "requires_confirmation": True,
    } for legacy in legacy_rows)
    return results


def collection(conn, session, owner):
    session_id = session["session_id"]
    row = intake(conn, session_id)
    saved = session_summary(conn, session_id, owner)
    behavior = saved["behavioral"]
    job = saved["analysis_job"]
    model_job = job if job and job["kind"] == "multimodal" else None
    from focus_checkpoints import checkpoint_exists
    blockers, sources, selected, _ = scientific_inputs(conn, session)
    try:
        consent = json.loads(session["consent_data_json"] or "{}")
    except (TypeError, ValueError):
        consent = {}
    previous_authorization = bool(isinstance(consent, dict) and consent.get("pdf_email_authorization"))
    return {
        "session_id": session_id,
        "status": session["status"],
        "details": ({**{key: row[key] for key in ("subject", "age", "sex_male", "use")},
                     "pdf_email_authorized": previous_authorization} if row else None),
        "legacy": not row and bool(saved["assets"] or behavior or job),
        "assets": [{key: asset[key] for key in ("asset_id", "modality", "original_filename")}
                   for asset in saved["assets"] if asset["upload_status"] == "uploaded" and asset["validation_status"] == "passed"],
        "cognition_recorded": bool(behavior and behavior["report_available"]),
        "cognition_compatible": selected is not None,
        "focus_unfinished": checkpoint_exists(conn, session_id),
        "formats": FILE_FORMATS,
        "selected_cognitive_source_id": selected["source_id"] if selected else None,
        "history": history_items(conn, session, sources, legacy_candidates(
            conn, session, row, recording_assets(conn, session))),
        "history_reason": HISTORY_BLOCKER,
        "email_delivery": row["email_delivery"] if row else "disabled",
        "email_attachment_available": bool(row and previous_authorization and attachments_allowed()),
        "email_available": bool(public_app_url()),
        "verified_email": conn.execute("SELECT email FROM users WHERE user_id=? AND email_verified=1", (owner,)).fetchone()["email"],
        "can_begin": not blockers and session["status"] not in ("cancelled", "completed"),
        "blockers": blockers,
        "job": model_job,
    }


@router.get("/{session_id}")
def get_collection(session_id: str, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn:
        return collection(conn, owned_session(conn, session_id, owner), owner)


@router.put("/{session_id}/details")
def save_details(session_id: str, body: Details, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        session = owned_session(conn, session_id, owner)
        ensure_editable(conn, session)
        if conn.execute("SELECT 1 FROM uploaded_assets WHERE session_id=?", (session_id,)).fetchone() or conn.execute(
            "SELECT 1 FROM behavioral_sessions WHERE assessment_session_id=?", (session_id,),
        ).fetchone():
            raise HTTPException(409, "Details are locked after measurements are added. Start a new analysis to change the assessed individual or details.")
        marked_at = datetime.now(timezone.utc).isoformat()
        previous = intake(conn, session_id)
        permission = {"consent_version": CONSENT_VERSION, "scope": "permission_attestation",
                      "age_group": "minor" if body.age < 18 else "adult",
                      **body.model_dump(exclude={"age", "sex_male", "pdf_email_authorized"})}
        try:
            prior_consent = json.loads(session["consent_data_json"] or "{}")
        except (TypeError, ValueError):
            prior_consent = {}
        same_intake = bool(previous and all(previous[key] == getattr(body,key) for key in ("subject","age","sex_male","use")))
        previous_request = prior_consent.get("pdf_email_authorization") if isinstance(prior_consent, dict) else None
        requested = body.pdf_email_authorized
        if requested is None:
            # Preserve exact recipient binding; omission never grants a new recipient.
            if same_intake and isinstance(previous_request, dict) and email_preference_enabled(permission):
                permission["pdf_email_authorization"] = previous_request
        else:
            record_pdf_email_authorization(conn, permission, owner=owner, session_id=session_id, requested=requested,
                first_party=body.subject == "self" and body.age >= 18 and body.adult_permission and body.use == "new")
        mode = "disabled"
        if body.auto_report_email and account_email_enabled(conn,owner) and public_app_url():
            mode = "pdf_attachment" if permission.get("pdf_email_authorization") and attachments_allowed() else "secure_link"
        conn.execute("""INSERT INTO multimodal_intake(session_id,subject,age,sex_male,use,email_delivery)
            VALUES (?,?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET subject=excluded.subject,age=excluded.age,
            sex_male=excluded.sex_male,use=excluded.use,
            email_delivery=CASE WHEN multimodal_intake.email_delivery='disabled' THEN 'disabled'
                WHEN multimodal_intake.email_delivery='secure_link' AND excluded.email_delivery='pdf_attachment'
                    AND ?=0 THEN 'secure_link'
                ELSE excluded.email_delivery END,revision=revision+1""",
            (session_id, body.subject, body.age, body.sex_male, body.use, mode, int(requested is True)))
        conn.execute("""UPDATE assessment_sessions SET consent_status='acknowledged',consent_recorded_at=?,
            consent_data_json=?,updated_at=? WHERE session_id=?""", (marked_at, json.dumps(permission), int(time.time()), session_id))
        return collection(conn, owned_session(conn, session_id, owner), owner)


@router.put("/{session_id}/delivery")
def save_delivery(session_id: str, body: Delivery, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        session = owned_session(conn, session_id, owner)
        ensure_editable(conn, session)
        if body.mode != "disabled":
            if not public_app_url():
                raise HTTPException(409, "Secure report links are unavailable in this installation.")
            if (session["consent_status"] != "acknowledged" or not email_preference_enabled(session["consent_data_json"])
                    or not account_email_enabled(conn,owner)):
                raise HTTPException(409, "Report email is not enabled for this assessment.")
        if body.mode == "pdf_attachment":
            try:
                permission = json.loads(session["consent_data_json"] or "{}")
            except (TypeError, ValueError):
                permission = {}
            if not isinstance(permission, dict) or not permission.get("pdf_email_authorization") or not attachments_allowed():
                raise HTTPException(409, "Use a secure report link for this assessment.")
        if not conn.execute("UPDATE multimodal_intake SET email_delivery=? WHERE session_id=?", (body.mode, session_id)).rowcount:
            raise HTTPException(409, "Save the analysis details first.")
        return collection(conn, session, owner)


@router.post("/{session_id}/abandon", status_code=204)
def abandon(session_id: str, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        session = owned_session(conn, session_id, owner)
        if session["status"] != "cancelled":
            ensure_editable(conn, session)
            conn.execute("UPDATE assessment_sessions SET status='cancelled',updated_at=? WHERE session_id=?", (int(time.time()), session_id))


def require_recording_intake(conn, session_id, owner, modality):
    session = owned_session(conn, session_id, owner)
    ensure_editable(conn, session)
    row = intake(conn, session_id)
    if not row or session["consent_status"] != "acknowledged":
        raise HTTPException(409, "Complete the assessment details and record permission before adding recordings.")
    if modality == "mri" and "eeg" not in active_recordings(conn, session_id):
        raise HTTPException(409, "Add an EEG recording that passes the file check first.")
    return row["revision"]


def require_cognitive_intake(conn, session_id, owner):
    session = owned_session(conn, session_id, owner)
    ensure_editable(conn, session)
    if not intake(conn, session_id) or set(active_recordings(conn, session_id)) != {"eeg", "mri"}:
        raise HTTPException(409, "Complete the recording collection before saving linked cognitive measurements.")


@router.post("/{session_id}/retry-email", status_code=204)
def retry_email(session_id: str, authorization: str | None = Header(default=None)):
    from report_jobs import wake_worker
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        session = owned_session(conn, session_id, owner)
        if not account_email_enabled(conn,owner) or not email_preference_enabled(session["consent_data_json"]):
            raise HTTPException(409, "Assessment email is disabled.")
        if not public_app_url():
            raise HTTPException(409, "Secure report-link delivery is unavailable in this installation.")
        updated = conn.execute("""UPDATE report_jobs SET email_status='pending',email_attempts=0,next_email_at=0
            WHERE session_id=? AND owner_user_id=? AND kind='multimodal' AND status='completed'
            AND email_status='failed' AND email_delivery IN ('secure_link','pdf_attachment')
            AND EXISTS (SELECT 1 FROM multimodal_intake m
                WHERE m.session_id=? AND m.email_delivery=report_jobs.email_delivery)""",
            (session_id, owner, session_id)).rowcount
        if not updated:
            raise HTTPException(409, "There is no failed delivery to retry.")
        from report_lifecycle import reset_documents_for_retry
        reset_documents_for_retry(conn,session_id,owner)
    wake_worker()

@router.post("/{session_id}/cognitive-history/{source_id}")
def use_cognitive_history(session_id: str, source_id: str, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        require_cognitive_intake(conn, session_id, owner)
        session = owned_session(conn, session_id, owner)
        if source_id.startswith(CONFIRM_PREFIX):
            source_id=attest_legacy(conn,session,intake(conn,session_id),recording_assets(conn,session),source_id[len(CONFIRM_PREFIX):])
        _, sources, _, _ = scientific_inputs(conn, session)
        source = next((row for row in sources if row["source_id"] == source_id), None)
        if (not source or not (source.get("fresh") or source.get("selected")
                               or history_items(conn, session, [source], []))):
            raise HTTPException(404, "No verified cognitive record is available for these recordings.")
        if source.get("source_kind") == "browser":
            grant_browser_source(conn, session, recording_assets(conn, session), source)
        elif source["issuer"]:
            pdf = conn.execute("SELECT issued_pdf FROM amfn_behavior_sources WHERE source_id=?", (source_id,)).fetchone()[0]
            attach_signed_pdf(conn, session, owner, pdf)
        select_source(conn, session_id, source_id)
        return collection(conn, session, owner)


class CognitivePdfImport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pdf_base64: str = Field(min_length=1, max_length=2_796_204)


@router.post("/{session_id}/cognitive-pdf-import")
def import_cognitive_pdf(session_id: str, body: CognitivePdfImport, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    return match_cognitive_pdf(session_id, owner, decode_pdf(body.pdf_base64))


@router.post("/{session_id}/cognitive-report")
def verify_cognitive_report(session_id: str, file: UploadFile, authorization: str | None = Header(default=None)):
    """Resolve an exact trusted PDF digest or an unchanged cached descriptive export."""
    owner = current_user(authorization)["user_id"]
    pdf = file.file.read(8 * 1024 * 1024 + 1)
    if len(pdf) > 8 * 1024 * 1024:
        raise HTTPException(413, "Choose a cognitive PDF smaller than 8 MB.")
    if not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-1024:]:
        raise HTTPException(422, "Choose a valid cognitive PDF.")
    return match_cognitive_pdf(session_id, owner, pdf)


def match_cognitive_pdf(session_id, owner, pdf):
    from pdf_delivery import cognitive_presentations

    digest = hashlib.sha256(pdf).hexdigest()
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        require_cognitive_intake(conn, session_id, owner)
        session = owned_session(conn, session_id, owner)
        _, sources, _, _ = scientific_inputs(conn, session)
        signed = attach_signed_pdf(conn, session, owner, pdf)
        if not signed and (browser := verify_browser_pdf(conn, session, sources, pdf)):
            grant_browser_source(conn, session, recording_assets(conn, session), browser)
            select_source(conn, session_id, browser["source_id"])
            return {"compatible": True, "collection": collection(conn, session, owner)}
        source = next((row for row in sources if digest == row["pdf_sha256"]), None)
        if signed or source:
            select_source(conn, session_id, signed or source["source_id"])
            return {"compatible": True, "collection": collection(conn, session, owner)}
        row = conn.execute("""SELECT b.payload_json,b.task_version FROM behavioral_sessions b
            JOIN assessment_sessions s ON b.assessment_session_id=s.session_id WHERE b.owner_user_id=?
            AND s.owner_user_id=? AND b.participant_id=s.participant_id
            AND s.consent_status='acknowledged' AND b.status='completed'
            AND b.cognitive_pdf=?""", (owner, owner, pdf)).fetchone()
        for legacy in legacy_candidates(conn,session,intake(conn,session_id),recording_assets(conn,session)):
            attempt = legacy["session_id"]
            canonical = stored_browser_pdf(conn, owner, attempt)
            if (canonical == pdf or pdf in cognitive_presentations(conn, owner, attempt)):
                return {"compatible":False,"confirmation_source":CONFIRM_PREFIX+attempt,"reason":"Confirm the original age and subject before reusing this report."}
        if not row:
            raise HTTPException(422, "This report could not be verified for the current analysis.")
        if not complete_tasks(json.loads(row["payload_json"]), row["task_version"]):
            raise HTTPException(422, "This assessment is incomplete.")
        return {"compatible": False, "reason": "Report verified but not compatible with the current participant, age or task protocol. Select a matching assessment or complete a new one."}


@router.get("/{session_id}/cognitive-history/{source_id}/pdf")
def download_source_report(session_id: str, source_id: str, authorization: str | None = Header(default=None),
                           preview: bool = False):
    from pdf_delivery import associated_cognitive_document, pdf_headers, saved_cognitive_pdf, signed_history_cognitive_pdf
    owner = current_user(authorization)["user_id"]
    missing = "This compatible cognitive PDF is unavailable."
    with closing(db()) as conn:
        session = owned_session(conn, session_id, owner)
        if session["consent_status"] != "acknowledged" or session["status"] == "cancelled":
            raise HTTPException(404, missing)
        completed = conn.execute("""SELECT j.inputs_json,r.report_id FROM report_jobs j JOIN classification_reports r
            ON r.report_id=j.report_id AND r.run_id=j.job_id AND r.session_id=j.session_id AND r.owner_user_id=j.owner_user_id
            WHERE j.session_id=? AND j.owner_user_id=? AND j.status='completed' AND j.kind='multimodal'
            ORDER BY j.created_at DESC LIMIT 1""", (session_id, owner)).fetchone()
        if completed:
            snapshot = json.loads(completed["inputs_json"])
            if (snapshot.get("cognitive_pdf_reference") or {}).get("source_id") != source_id:
                raise HTTPException(404, missing)
            _, pdf = associated_cognitive_document(conn, completed["report_id"], owner, prepare=True)
        else:
            _, sources, _, _ = scientific_inputs(conn, session)
            source = next((row for row in sources if row["source_id"] == source_id), None)
            if (not source or not (source["issued_pdf_sha256"] or source.get("pdf_available"))
                    or not (source.get("fresh") or source.get("selected") or history_items(conn, session, [source], []))):
                raise HTTPException(404, missing)
            if source.get("source_kind") == "browser":
                pdf = saved_cognitive_pdf(conn, source["origin_id"], owner, attempt_id=source["attempt_id"])
            else:
                pdf = signed_history_cognitive_pdf(conn, session, owner, source)
        if pdf is None:
            raise HTTPException(404, missing)
    return Response(pdf, media_type="application/pdf",
                    headers=pdf_headers("AttenDx-cognitive-report.pdf", preview))
