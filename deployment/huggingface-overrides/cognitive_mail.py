"""Durable report email for authorized standalone cognitive assessments."""
import json, time, logging
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4
from auth import account_email_enabled, db, send_email
from fastapi import HTTPException
from mail_delivery import (COGNITIVE_FILENAME, DeliveryUncertain, report_attachment_authorized,
                           email_preference_enabled, report_notification,
                           retire_expired_delivery, validated_pdfs)

log=logging.getLogger("attendx.cognitive_mail")

def permitted(consent):
    if not email_preference_enabled(consent):
        return False
    try: c=json.loads(consent or "{}")
    except (TypeError,ValueError): return False
    if c.get("age_group")=="adult":
        return c.get("adult_acknowledged") is True and c.get("consent_version") in ("attendx-focus-adult-v1","attendx-focus-self-v2")
    return (c.get("age_group")=="minor" and c.get("consent_version")=="attendx-focus-minor-v1"
            and c.get("guardian_acknowledged") is True and c.get("child_assent")=="yes" and c.get("authorized_use") is True)

def delivery_mode(consent, *, owner=None, session_id=None, recipient=None, attempt_id=None):
    from report_jobs import public_app_url
    if not permitted(consent) or not public_app_url(): return None
    if report_attachment_authorized(consent, owner=owner, session_id=session_id, recipient=recipient,
                                    inputs={"cognitive_attempt_id":attempt_id}):
        return "pdf_attachment"
    return "secure_link"

def enqueue_cognitive_mail(conn, assessment_id, attempt_id, owner, consent):
    if not account_email_enabled(conn,owner): return False
    recipient=conn.execute("SELECT email FROM users WHERE user_id=? AND email_verified=1",(owner,)).fetchone()
    if not recipient: return False
    mode=delivery_mode(consent,owner=owner,session_id=assessment_id,recipient=recipient["email"],attempt_id=attempt_id)
    if not mode: return False
    conn.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,kind,status,phase,email_status,email_delivery)
        VALUES(?,?,?,?,?,?,'cognitive_mail','completed','completed','pending',?)
        ON CONFLICT(session_id,fingerprint) DO NOTHING""",
        (str(uuid4()),assessment_id,owner,attempt_id,"{}",datetime.now(timezone.utc).isoformat(),mode))
    return True

JOIN="""FROM report_jobs j JOIN assessment_sessions s ON s.session_id=j.session_id AND s.owner_user_id=j.owner_user_id
    JOIN behavioral_sessions b ON b.session_id=j.fingerprint AND b.assessment_session_id=s.session_id AND b.owner_user_id=j.owner_user_id AND b.participant_id=s.participant_id
    JOIN users u ON u.user_id=j.owner_user_id AND u.email_verified=1
    WHERE j.kind='cognitive_mail' AND j.status='completed' AND j.email_delivery IN ('pdf_attachment','secure_link')
    AND s.analysis_type='cognitive' AND s.consent_status='acknowledged' AND s.status<>'cancelled' AND b.status='completed'"""

def retry_failed_cognitive_mail(assessment_id, owner):
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT j.job_id,s.consent_data_json " + JOIN +
            " AND j.session_id=? AND j.owner_user_id=? AND j.email_status='failed'",
            (assessment_id, owner)).fetchone()
        if not row or not account_email_enabled(conn,owner) or not delivery_mode(row["consent_data_json"]):
            raise HTTPException(404, "No eligible failed delivery was found for this assessment.")
        conn.execute("""UPDATE report_jobs SET email_status='pending',email_attempts=0,next_email_at=0
            WHERE job_id=? AND email_status='failed'""", (row["job_id"],))
        from report_lifecycle import set_document_state
        set_document_state(conn,row["job_id"],"preparing",attempts=0)
    from report_jobs import wake_worker
    wake_worker()


def mail_recipient(conn, job_id, status, lease):
    return conn.execute("SELECT u.email,s.consent_data_json,j.session_id,j.email_delivery,j.owner_user_id,j.fingerprint " + JOIN +
        " AND j.job_id=? AND j.email_status=? AND j.next_email_at=?", (job_id,status,lease)).fetchone()


def _allowed(conn, current, email):
    return bool(current and current["email"] == email and permitted(current["consent_data_json"])
                and account_email_enabled(conn,current["owner_user_id"]))


def _attach(current):
    return current["email_delivery"] == "pdf_attachment" and delivery_mode(current["consent_data_json"],
        owner=current["owner_user_id"],session_id=current["session_id"],recipient=current["email"],
        attempt_id=current["fingerprint"]) == "pdf_attachment"


def _update_pending(conn, job_id, lease, status, *, delay=0, documents=None, attempts=None):
    changed=conn.execute("""UPDATE report_jobs SET email_status=?,next_email_at=?
        WHERE job_id=? AND email_status='pending' AND next_email_at=?""",
        (status,time.time()+delay,job_id,lease)).rowcount
    if changed and documents:
        from report_lifecycle import PDF_NOTICE_ATTEMPT, enqueue_notice, set_document_state
        set_document_state(conn,job_id,documents,attempts=attempts)
        if attempts and attempts >= PDF_NOTICE_ATTEMPT:
            enqueue_notice(conn,job_id,"documents")


def deliver_cognitive_next(*, sender=None):
    from pdf_delivery import saved_cognitive_pdf
    from report_jobs import public_app_url
    from report_lifecycle import PDF_RETRY_DELAYS, set_document_state

    now=time.time()
    prep_lease=now+180
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        retire_expired_delivery(conn,"cognitive_mail",now)
        row=conn.execute("SELECT j.job_id,j.email_attempts,j.email_delivery,u.email,s.consent_data_json,j.owner_user_id " + JOIN +
            " AND j.email_status='pending' AND j.next_email_at<=? ORDER BY j.created_at LIMIT 1",(now,)).fetchone()
        if not row:
            return False
        if not account_email_enabled(conn,row["owner_user_id"]) or not permitted(row["consent_data_json"]):
            conn.execute("UPDATE report_jobs SET email_status='disabled' WHERE job_id=?",(row["job_id"],))
            return True
        conn.execute("UPDATE report_jobs SET next_email_at=? WHERE job_id=?",(prep_lease,row["job_id"]))
        progress=conn.execute("SELECT document_attempts FROM report_job_progress WHERE job_id=?",(row["job_id"],)).fetchone()
        attempts=progress["document_attempts"] if progress else 0
        current=mail_recipient(conn,row["job_id"],"pending",prep_lease)
        if not _allowed(conn,current,row["email"]):
            _update_pending(conn,row["job_id"],prep_lease,"disabled")
            return True
        set_document_state(conn,row["job_id"],"preparing")

    pdf=None
    try:
        with closing(db()) as conn:
            pdf=saved_cognitive_pdf(conn,current["session_id"],current["owner_user_id"],attempt_id=current["fingerprint"])
        validated_pdfs((pdf,),maximum_bytes=4_000_000)
    except Exception as exc:
        pdf=None
        attempts+=1
        log.warning("Cognitive PDF preparation deferred (%s)",type(exc).__name__)
        exhausted=attempts>len(PDF_RETRY_DELAYS)
        with closing(db()) as conn, conn:
            _update_pending(conn,row["job_id"],prep_lease,"failed" if exhausted else "pending",
                delay=0 if exhausted else PDF_RETRY_DELAYS[attempts-1],
                documents="unavailable" if exhausted else "preparing",attempts=attempts)
        return True

    base=public_app_url()
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        latest=mail_recipient(conn,row["job_id"],"pending",prep_lease)
        if not _allowed(conn,latest,row["email"]):
            _update_pending(conn,row["job_id"],prep_lease,"disabled")
            return True
        if not base:
            _update_pending(conn,row["job_id"],prep_lease,"failed")
            return True
        if time.time() >= prep_lease:
            return True
        send_lease=time.time()+180
        claimed=conn.execute("""UPDATE report_jobs SET email_status='sending',email_attempts=email_attempts+1,next_email_at=?
            WHERE job_id=? AND email_status='pending' AND next_email_at=?""",
            (send_lease,row["job_id"],prep_lease)).rowcount
        if not claimed:
            return True
        document_state="ready" if pdf is not None else "unavailable"
        set_document_state(conn,row["job_id"],document_state,attempts=attempts)

    status="disabled"
    sent_mode=None
    try:
        with closing(db()) as conn:
            final=mail_recipient(conn,row["job_id"],"sending",send_lease)
            allowed=_allowed(conn,final,row["email"])
        if allowed and time.time() < send_lease:
            attach=bool(pdf is not None and len(pdf)<=2*1024*1024 and _attach(final))
            attachments=((COGNITIVE_FILENAME,pdf),) if attach else ()
            message=report_notification(base,final["email"],final["session_id"],cognitive=True,attachments=attachments,
                message_id=row["job_id"],attempt_id=final["fingerprint"],documents_unavailable=pdf is None)
            (sender or send_email)(message)
            status="sent"
            sent_mode="pdf_attachment" if attach else "secure_link"
    except DeliveryUncertain:
        status="delivery_uncertain"
    except Exception as exc:
        log.warning("Cognitive report delivery attempt failed (%s)",type(exc).__name__)
        status="failed" if row["email_attempts"]>=2 else "pending"
    with closing(db()) as conn, conn:
        updated=conn.execute("""UPDATE report_jobs SET email_status=?,next_email_at=?,email_delivery=COALESCE(?,email_delivery)
            WHERE job_id=? AND email_status='sending' AND next_email_at=?""",
            (status,time.time()+30*(row["email_attempts"]+1),sent_mode,row["job_id"],send_lease)).rowcount
        if updated and status == "sent":
            set_document_state(conn,row["job_id"],document_state,attachment_count=int(sent_mode=="pdf_attachment"))
    return True
