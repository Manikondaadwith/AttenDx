"""Durable report email for authorized standalone cognitive assessments."""
import json, time, logging
from contextlib import closing
from datetime import datetime, timezone
from uuid import uuid4
from auth import db, send_email
from fastapi import HTTPException
from mail_delivery import (COGNITIVE_FILENAME, DeliveryUncertain, attachment_eligible,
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

def delivery_mode(consent):
    from report_jobs import public_app_url
    if not permitted(consent) or not public_app_url(): return None
    if attachment_eligible(adult_self=json.loads(consent).get("age_group")=="adult"): return "pdf_attachment"
    return "secure_link"

def enqueue_cognitive_mail(conn, assessment_id, attempt_id, owner, consent):
    mode = delivery_mode(consent)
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
    AND s.analysis_type='cognitive' AND s.consent_status='acknowledged' AND b.status='completed'"""

def retry_failed_cognitive_mail(assessment_id, owner):
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT j.job_id,s.consent_data_json " + JOIN +
            " AND j.session_id=? AND j.owner_user_id=? AND j.email_status='failed'",
            (assessment_id, owner)).fetchone()
        if not row or not delivery_mode(row["consent_data_json"]):
            raise HTTPException(404, "No eligible failed delivery was found for this assessment.")
        conn.execute("""UPDATE report_jobs SET email_status='pending',email_attempts=0,next_email_at=0
            WHERE job_id=? AND email_status='failed'""", (row["job_id"],))
    from report_jobs import wake_worker
    wake_worker()


def mail_recipient(conn, job_id, lease):
    return conn.execute("SELECT u.email,s.consent_data_json,j.session_id,j.email_delivery,j.owner_user_id,j.fingerprint " + JOIN +
        " AND j.job_id=? AND j.email_status='sending' AND j.next_email_at=?", (job_id,lease)).fetchone()


def deliver_cognitive_next():
    from report_jobs import public_app_url
    now=time.time(); lease=now+180
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        retire_expired_delivery(conn, "cognitive_mail", now)
        row=conn.execute("SELECT j.job_id,j.email_attempts,j.email_delivery,u.email,s.consent_data_json " + JOIN +
            " AND j.email_status='pending' AND j.next_email_at<=? ORDER BY j.created_at LIMIT 1",(now,)).fetchone()
        if not row: return False
        if not permitted(row['consent_data_json']):
            conn.execute("UPDATE report_jobs SET email_status='failed' WHERE job_id=?",(row['job_id'],));return True
        conn.execute("UPDATE report_jobs SET email_status='sending',email_attempts=email_attempts+1,next_email_at=? WHERE job_id=?",(lease,row['job_id']))
    status='failed'
    sent_mode=None
    try:
        with closing(db()) as conn:
            current=mail_recipient(conn,row['job_id'],lease)
        if current and current['email']==row['email'] and permitted(current['consent_data_json']) and current['email_delivery']==row['email_delivery']:
            mode=delivery_mode(current['consent_data_json'])
            if not mode: raise ValueError('No authorized delivery method')
            from pdf_delivery import saved_cognitive_pdf
            with closing(db()) as conn:
                canonical_pdf=saved_cognitive_pdf(conn,current['session_id'],current['owner_user_id'],
                                                  attempt_id=current['fingerprint'])
            if not canonical_pdf:
                raise ValueError('Cognitive PDF unavailable')
            with closing(db()) as conn:
                latest=mail_recipient(conn,row['job_id'],lease)
            if (latest and latest['email']==row['email'] and permitted(latest['consent_data_json'])
                    and latest['email_delivery']==row['email_delivery'] and time.time()<lease):
                attach=(latest['email_delivery']=='pdf_attachment'
                        and delivery_mode(latest['consent_data_json'])=='pdf_attachment')
                attachments=()
                if attach:
                    validated_pdfs((canonical_pdf,), maximum_bytes=2*1024*1024)
                    attachments=((COGNITIVE_FILENAME, canonical_pdf),)
                msg=report_notification(public_app_url(), latest['email'], latest['session_id'],
                                        cognitive=True, attachments=attachments, message_id=row['job_id'],
                                        attempt_id=latest['fingerprint'])
                send_email(msg);status='sent'
                sent_mode='pdf_attachment' if attach else 'secure_link'
    except DeliveryUncertain:
        status='delivery_uncertain'
    except Exception as exc:
        log.warning('Cognitive report delivery attempt failed (%s)',type(exc).__name__)
        status='failed' if row['email_attempts']>=2 else 'pending'
    with closing(db()) as conn, conn:
        conn.execute("""UPDATE report_jobs SET email_status=?,next_email_at=?,email_delivery=COALESCE(?,email_delivery)
            WHERE job_id=? AND email_status='sending' AND next_email_at=?""",(status,time.time()+30*(row['email_attempts']+1),sent_mode,row['job_id'],lease))
    return True
