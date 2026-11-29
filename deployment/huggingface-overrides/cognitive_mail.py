"""Durable automatic PDF delivery for newly disclosed adult self-assessments only."""
import json, time, logging
from contextlib import closing
from datetime import datetime, timezone
from email.message import EmailMessage
from uuid import uuid4
from auth import db, send_email
from mail_brand import add_branded_body

log=logging.getLogger("attendx.cognitive_mail")

def permitted(consent):
    try: c=json.loads(consent or "{}")
    except (TypeError,ValueError): return False
    return (isinstance(c,dict) and c.get("auto_report_email") is True and c.get("age_group")=="adult"
            and c.get("adult_acknowledged") is True and c.get("consent_version") in ("attendx-focus-adult-v1","attendx-focus-self-v2"))

def enqueue_cognitive_mail(conn, assessment_id, attempt_id, owner, consent):
    from report_jobs import attachments_allowed
    if not attachments_allowed() or not permitted(consent): return False
    conn.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,kind,status,phase,email_status,email_delivery)
        VALUES(?,?,?,?,?,?,'cognitive_mail','completed','completed','pending','pdf_attachment')
        ON CONFLICT(session_id,fingerprint) DO NOTHING""",
        (str(uuid4()),assessment_id,owner,attempt_id,"{}",datetime.now(timezone.utc).isoformat()))
    return True

JOIN="""FROM report_jobs j JOIN assessment_sessions s ON s.session_id=j.session_id AND s.owner_user_id=j.owner_user_id
    JOIN behavioral_sessions b ON b.session_id=j.fingerprint AND b.assessment_session_id=s.session_id AND b.owner_user_id=j.owner_user_id AND b.participant_id=s.participant_id
    JOIN users u ON u.user_id=j.owner_user_id AND u.email_verified=1
    WHERE j.kind='cognitive_mail' AND j.status='completed' AND j.email_delivery='pdf_attachment'
    AND s.analysis_type='cognitive' AND s.consent_status='acknowledged' AND b.status='completed' AND b.cognitive_pdf IS NOT NULL"""

def deliver_cognitive_next():
    from report_jobs import attachments_allowed
    if not attachments_allowed(): return False
    now=time.time(); lease=now+180
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row=conn.execute("SELECT j.job_id,j.email_attempts,u.email,s.consent_data_json " + JOIN +
            " AND j.email_status IN ('pending','sending') AND j.next_email_at<=? ORDER BY j.created_at LIMIT 1",(now,)).fetchone()
        if not row: return False
        if not permitted(row['consent_data_json']):
            conn.execute("UPDATE report_jobs SET email_status='failed' WHERE job_id=?",(row['job_id'],));return True
        conn.execute("UPDATE report_jobs SET email_status='sending',email_attempts=email_attempts+1,next_email_at=? WHERE job_id=?",(lease,row['job_id']))
    status='failed'
    try:
        with closing(db()) as conn:
            current=conn.execute("SELECT u.email,s.consent_data_json,b.cognitive_pdf,j.session_id " + JOIN +
                " AND j.job_id=? AND j.email_status='sending' AND j.next_email_at=?",(row['job_id'],lease)).fetchone()
        if current and current['email']==row['email'] and permitted(current['consent_data_json']) and attachments_allowed():
            pdf=current['cognitive_pdf']
            if not isinstance(pdf,bytes) or not pdf.startswith(b'%PDF-') or len(pdf)>2*1024*1024: raise ValueError('Invalid cached cognitive PDF')
            msg=EmailMessage();msg['To']=current['email'];msg['Subject']='Your AttenDx cognitive report is ready'
            msg['Message-ID']=f"<{row['job_id']}@attendx.local>"
            msg.set_content('Your cognitive assessment is complete. Your report is attached and is also available in Analysis History. Research use only.')
            add_branded_body(msg,'Your cognitive report is ready','<p>Your cognitive assessment is complete. Your report is attached and is also available in Analysis History.</p><p>Research use only.</p>')
            msg.add_attachment(pdf,maintype='application',subtype='pdf',filename='AttenDx-cognitive-report.pdf')
            send_email(msg);status='sent'
    except Exception as exc:
        log.warning('Cognitive report delivery attempt failed (%s)',type(exc).__name__)
        status='failed' if row['email_attempts']>=2 else 'pending'
    with closing(db()) as conn, conn:
        conn.execute("UPDATE report_jobs SET email_status=?,next_email_at=? WHERE job_id=? AND email_status='sending' AND next_email_at=?",(status,time.time()+30*(row['email_attempts']+1),row['job_id'],lease))
    return True
