"""Durable report email for authorized standalone cognitive assessments."""
import json, time, logging
from contextlib import closing
from datetime import datetime, timezone
from email.message import EmailMessage
from html import escape
from uuid import uuid4
from auth import db, send_email
from fastapi import HTTPException
from mail_delivery import DeliveryUncertain, retire_expired_delivery
from mail_brand import add_branded_body

log=logging.getLogger("attendx.cognitive_mail")

def permitted(consent):
    try: c=json.loads(consent or "{}")
    except (TypeError,ValueError): return False
    if not isinstance(c,dict) or c.get("auto_report_email", True) is not True:
        return False
    if c.get("age_group")=="adult":
        return c.get("adult_acknowledged") is True and c.get("consent_version") in ("attendx-focus-adult-v1","attendx-focus-self-v2")
    return (c.get("age_group")=="minor" and c.get("consent_version")=="attendx-focus-minor-v1"
            and c.get("guardian_acknowledged") is True and c.get("child_assent")=="yes" and c.get("authorized_use") is True)

def delivery_mode(consent):
    from report_jobs import attachments_allowed, public_app_url
    if not permitted(consent): return None
    if json.loads(consent).get("age_group")=="adult" and attachments_allowed(): return "pdf_attachment"
    return "secure_link" if public_app_url() else None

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
    AND s.analysis_type='cognitive' AND s.consent_status='acknowledged' AND b.status='completed' AND b.cognitive_pdf IS NOT NULL"""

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
    try:
        with closing(db()) as conn:
            current=conn.execute("SELECT u.email,s.consent_data_json,b.cognitive_pdf,j.session_id,j.email_delivery " + JOIN +
                " AND j.job_id=? AND j.email_status='sending' AND j.next_email_at=?",(row['job_id'],lease)).fetchone()
        if current and current['email']==row['email'] and permitted(current['consent_data_json']) and current['email_delivery']==row['email_delivery']:
            mode=delivery_mode(current['consent_data_json'])
            if not mode: raise ValueError('No authorized delivery method')
            msg=EmailMessage();msg['To']=current['email'];msg['Subject']='Your AttenDx cognitive report is ready'
            msg['Message-ID']=f"<{row['job_id']}@attendx.local>"
            if current['email_delivery']=='pdf_attachment' and mode=='pdf_attachment':
                pdf=current['cognitive_pdf']
                if not isinstance(pdf,bytes) or not pdf.startswith(b'%PDF-') or len(pdf)>2*1024*1024: raise ValueError('Invalid cached cognitive PDF')
                msg.set_content('Your cognitive assessment is complete. Your report is attached and is also available in Analysis History. Research use only.')
                add_branded_body(msg,'Your cognitive report is ready','<p>Your cognitive assessment is complete. Your report is attached and is also available in Analysis History.</p><p>Research use only.</p>')
                msg.add_attachment(pdf,maintype='application',subtype='pdf',filename='AttenDx-cognitive-report.pdf')
            else:
                base=public_app_url()
                if not base: raise ValueError('Secure report links unavailable')
                link=base+'/?workspace=history'
                msg.set_content('Your cognitive report is ready. Sign in to view and download it from Analysis History: '+link+'\nResearch use only.')
                add_branded_body(msg,'Your cognitive report is ready',f'<p>Sign in to view and download your report from <a href="{escape(link, quote=True)}">Analysis History</a>.</p><p>Research use only.</p>')
            send_email(msg);status='sent'
    except DeliveryUncertain:
        status='delivery_uncertain'
    except Exception as exc:
        log.warning('Cognitive report delivery attempt failed (%s)',type(exc).__name__)
        status='failed' if row['email_attempts']>=2 else 'pending'
    with closing(db()) as conn, conn:
        conn.execute("UPDATE report_jobs SET email_status=?,next_email_at=? WHERE job_id=? AND email_status='sending' AND next_email_at=?",(status,time.time()+30*(row['email_attempts']+1),row['job_id'],lease))
    return True
