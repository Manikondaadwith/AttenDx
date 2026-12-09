"""Persistent delivery lifecycle for multimodal analyses; no scientific side effects."""
from email.message import EmailMessage
from html import escape
from urllib.parse import urlencode

from mail_brand import add_branded_body
from mail_delivery import DeliveryUncertain, email_preference_enabled

QUEUE_DELAY = 20 * 60
INTERRUPTION_GRACE = 60
NOTICE_LEASE = 180
PDF_RETRY_DELAYS = (60, 180, 600, 1800, 7200)
PDF_NOTICE_ATTEMPT = 3
# A live heartbeat is not a failure. Delay budgets are phase-specific.
PHASE_DELAYS = {
    "validating": 15 * 60,
    "preprocessing_eeg": 45 * 60,
    "preprocessing_mri": 3 * 60 * 60,
    "zero_gpu_wait": 3 * 60 * 60,
    "fusion": 30 * 60,
}
DEFAULT_PHASE_DELAY = 60 * 60


def ensure_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS report_job_progress (
        job_id TEXT PRIMARY KEY REFERENCES report_jobs(job_id) ON DELETE CASCADE,
        queued_at REAL NOT NULL DEFAULT 0,
        phase_started_at REAL NOT NULL DEFAULT 0,
        interrupted_at REAL NOT NULL DEFAULT 0,
        document_attempts INTEGER NOT NULL DEFAULT 0,
        document_status TEXT NOT NULL DEFAULT 'unknown',
        attachment_count INTEGER
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS report_job_notices (
        job_id TEXT NOT NULL REFERENCES report_jobs(job_id) ON DELETE CASCADE,
        kind TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        attempts INTEGER NOT NULL DEFAULT 0,
        next_at REAL NOT NULL DEFAULT 0,
        PRIMARY KEY(job_id, kind)
    )""")
    conn.execute("""CREATE INDEX IF NOT EXISTS idx_report_job_notices_pending
        ON report_job_notices(status, next_at)""")


def record_submission(conn, job_id, now):
    conn.execute("""INSERT INTO report_job_progress(job_id, queued_at, phase_started_at)
        VALUES(?,?,?) ON CONFLICT(job_id) DO UPDATE SET
        queued_at=excluded.queued_at,phase_started_at=excluded.phase_started_at,interrupted_at=0
        """, (job_id, now, now))


def record_start(conn, job_id, now):
    conn.execute("""UPDATE report_job_progress SET phase_started_at=?, interrupted_at=0
        WHERE job_id=?""", (now, job_id))


def record_phase(conn, job_id, now):
    conn.execute("UPDATE report_job_progress SET phase_started_at=? WHERE job_id=?", (now, job_id))


def record_interruption(conn, job_id, now):
    conn.execute("""UPDATE report_job_progress SET queued_at=?,phase_started_at=?,interrupted_at=?
        WHERE job_id=?""", (now, now, now, job_id))


def reset_documents_for_retry(conn, session_id, owner):
    conn.execute("""UPDATE report_job_progress SET document_attempts=0,document_status='preparing'
        WHERE job_id IN (SELECT job_id FROM report_jobs WHERE session_id=? AND owner_user_id=?
        AND kind='multimodal' AND status='completed' AND email_status='pending')
        AND document_status<>'ready'""", (session_id, owner))


def set_document_state(conn, job_id, status, *, attempts=None, attachment_count=None):
    conn.execute("""INSERT INTO report_job_progress(job_id,document_status,document_attempts,attachment_count)
        VALUES(?,?,COALESCE(?,0),?)
        ON CONFLICT(job_id) DO UPDATE SET document_status=excluded.document_status,
        document_attempts=COALESCE(?,report_job_progress.document_attempts),
        attachment_count=COALESCE(excluded.attachment_count,report_job_progress.attachment_count)
        """, (job_id, status, attempts, attachment_count, attempts))


def processing_status(status, phase, lease, queued_at, phase_started_at, interrupted_at, now):
    if status == "queued":
        if interrupted_at and now - interrupted_at >= INTERRUPTION_GRACE:
            return "interrupted"
        return "delayed" if queued_at and now - queued_at >= QUEUE_DELAY else "queued"
    if status == "running":
        if lease and now >= lease + INTERRUPTION_GRACE:
            return "interrupted"
        if phase_started_at and now - phase_started_at >= PHASE_DELAYS.get(phase, DEFAULT_PHASE_DELAY):
            return "delayed"
        return "processing"
    return status


def public_progress(conn, job, now):
    row = conn.execute("SELECT * FROM report_job_progress WHERE job_id=?", (job["job_id"],)).fetchone()
    dates = (row["queued_at"], row["phase_started_at"], row["interrupted_at"]) if row else (0, 0, 0)
    return {
        "processing_status": processing_status(job["status"], job["phase"], job["lease_until"], *dates, now),
        "document_status": row["document_status"] if row else "unknown",
        "email_attachment_count": row["attachment_count"] if row else None,
    }


def enqueue_notice(conn, job_id, kind):
    conn.execute("""INSERT INTO report_job_notices(job_id,kind) VALUES(?,?)
        ON CONFLICT(job_id,kind) DO NOTHING""", (job_id, kind))


def detect_notices(conn, now):
    """One notice per analysis for delay/interruption, and one for terminal failure."""
    # Only explicitly registered submissions are eligible. Pre-migration history
    # and legacy completion deliveries never generate unsolicited old notices.
    predicates = {"failed": "j.status='failed'", "delay": """(
        j.status='queued' AND (p.queued_at<=? OR (p.interrupted_at>0 AND p.interrupted_at<=?))
        OR j.status='running' AND ((j.lease_until>0 AND j.lease_until<=?)
          OR (p.phase_started_at>0 AND p.phase_started_at<=?-CASE j.phase
              WHEN 'validating' THEN ? WHEN 'preprocessing_eeg' THEN ?
              WHEN 'preprocessing_mri' THEN ? WHEN 'zero_gpu_wait' THEN ?
              WHEN 'fusion' THEN ? ELSE ? END)))"""}
    delay_args = (now-QUEUE_DELAY, now-INTERRUPTION_GRACE, now-INTERRUPTION_GRACE, now,
                  PHASE_DELAYS["validating"], PHASE_DELAYS["preprocessing_eeg"],
                  PHASE_DELAYS["preprocessing_mri"], PHASE_DELAYS["zero_gpu_wait"],
                  PHASE_DELAYS["fusion"], DEFAULT_PHASE_DELAY)
    for kind, predicate in predicates.items():
        conn.execute(f"""INSERT INTO report_job_notices(job_id,kind)
            SELECT j.job_id,? FROM report_jobs j JOIN report_job_progress p ON p.job_id=j.job_id
            WHERE j.kind='multimodal' AND p.queued_at>0
                AND j.email_delivery IN ('secure_link','pdf_attachment') AND {predicate}
                AND NOT EXISTS (SELECT 1 FROM report_job_notices n WHERE n.job_id=j.job_id AND n.kind=?)
            ORDER BY p.queued_at LIMIT 20
            ON CONFLICT(job_id,kind) DO NOTHING""",
            (kind, *(delay_args if kind == "delay" else ()), kind))


def status_message(base, recipient, row):
    kind = row["kind"]
    reference = row["session_id"]
    cognitive = row.get("job_kind") == "cognitive_mail"
    route = ({"cognitive-report": row["session_id"], "attempt": row["fingerprint"]} if cognitive
             else {"analysis-report": row["report_id"]} if kind == "documents" else {"analysis-job": row["job_id"]})
    link = f"{base}/?{urlencode(route)}"
    if kind == "failed":
        title = "Your AttenDx analysis did not complete"
        status = "Analysis failed"
        phase = {
            "validating": "The assessment inputs could not be validated.",
            "preprocessing_eeg": "The EEG recording could not be processed.",
            "preprocessing_mri": "The MRI recording could not be processed.",
            "fusion": "The assessment results could not be combined.",
        }.get(row["phase"], "The processing service could not finish this assessment.")
        body = f"{phase} Sign in to review the status and retry the analysis if available."
    elif kind == "documents":
        title = ("Your AttenDx cognitive report is available; the PDF is pending" if cognitive else
                 "Your AttenDx report is available; PDFs are still pending")
        status = ("Cognitive assessment complete; PDF preparation delayed" if cognitive else
                  "Analysis complete; PDF preparation delayed")
        body = ("Your result is saved. Open it securely in AttenDx. "
                "The report documents couldn't be prepared yet. AttenDx will retry automatically "
                "while attempts remain; you can also try the PDF download in the app.")
    else:
        title = "Your AttenDx analysis is taking longer than expected"
        status = ("Processing interrupted" if row["processing_status"] == "interrupted" else
                  "Analysis still queued" if row["job_status"] == "queued" else "Analysis delayed")
        body = ("There is no need to resubmit. Sign in to check current progress. "
                "You'll still receive the ordinary completion email if the assessment finishes.")
    msg = EmailMessage()
    msg["To"] = recipient
    msg["Subject"] = title
    msg["Message-ID"] = f'<{row["job_id"]}.{kind}@attendx.local>'
    msg.set_content(f"Assessment reference: {reference}\nStatus: {status}\n\n{body}\n\nView in AttenDx: {link}")
    add_branded_body(msg, title, f"<p>Assessment reference: {escape(reference)}</p>"
                     f"<p>Status: {escape(status)}</p><p>{escape(body)}</p>"
                     f'<p><a href="{escape(link, quote=True)}">View in AttenDx</a></p>')
    return msg


def _notice_permission(conn, row):
    from auth import account_email_enabled
    if not row:
        return False
    if row["job_kind"] == "cognitive_mail":
        from cognitive_mail import permitted
        intake_allowed = row["kind"] == "documents" and permitted(row["consent_data_json"])
    else:
        intake_allowed = row["intake_delivery"] in ("secure_link", "pdf_attachment")
    return (row["email"] and row["consent_status"] == "acknowledged"
            and row["session_status"] != "cancelled" and intake_allowed
            and row["email_delivery"] in ("secure_link", "pdf_attachment")
            and email_preference_enabled(row["consent_data_json"])
            and account_email_enabled(conn, row["owner_user_id"]))


def _notice_current(row):
    return (
        (row["kind"] == "failed" and row["job_status"] == "failed")
        or (row["kind"] == "delay" and row["job_status"] in ("queued", "running"))
        or (row["kind"] == "documents" and row["job_status"] == "completed"
            and (row["report_id"] or (row["job_kind"] == "cognitive_mail" and row["fingerprint"]))
            and row["document_status"] in ("preparing","unavailable") and row["email_status"] != "sent")
    )


def _current_processing(row, now):
    return processing_status(row["job_status"], row["phase"], row["lease_until"], row["queued_at"],
                             row["phase_started_at"], row["interrupted_at"], now)


_NOTICE_READ = """SELECT n.job_id,n.kind,n.attempts,n.next_at,j.status AS job_status,
    j.phase,j.lease_until,j.report_id,j.owner_user_id,j.session_id,j.email_status,j.email_delivery,
    j.kind AS job_kind,j.fingerprint,
    p.queued_at,p.phase_started_at,p.interrupted_at,p.document_status,
    m.email_delivery AS intake_delivery,s.consent_status,s.status AS session_status,s.consent_data_json,u.email
    FROM report_job_notices n JOIN report_jobs j ON j.job_id=n.job_id
      AND (j.kind='multimodal' OR (j.kind='cognitive_mail' AND n.kind='documents'))
    JOIN report_job_progress p ON p.job_id=j.job_id
    LEFT JOIN multimodal_intake m ON m.session_id=j.session_id
    JOIN assessment_sessions s ON s.session_id=j.session_id AND s.owner_user_id=j.owner_user_id
    LEFT JOIN users u ON u.user_id=j.owner_user_id AND u.email_verified=1 """


def deliver_notice_next(conn, public_url, send):
    if not public_url:
        return False
    from time import time
    now = time()
    lease = now + NOTICE_LEASE
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("""UPDATE report_job_notices SET status='delivery_uncertain'
            WHERE status='sending' AND next_at<=?""", (now,))
        detect_notices(conn, now)
        found = conn.execute(_NOTICE_READ + """WHERE n.status='pending' AND n.next_at<=?
            ORDER BY CASE n.kind WHEN 'failed' THEN 0 WHEN 'documents' THEN 1 ELSE 2 END,n.next_at,n.job_id
            LIMIT 1""", (now,)).fetchone()
        if not found:
            return False
        if not _notice_current(found) or not _notice_permission(conn, found):
            conn.execute("UPDATE report_job_notices SET status='suppressed' WHERE job_id=? AND kind=?",
                         (found["job_id"], found["kind"]))
            return True
        if found["kind"] == "delay" and _current_processing(found, now) not in ("delayed", "interrupted"):
            conn.execute("""UPDATE report_job_notices SET next_at=? WHERE job_id=? AND kind='delay'""",
                         (now+300, found["job_id"]))
            return True
        conn.execute("""UPDATE report_job_notices SET status='sending',attempts=attempts+1,next_at=?
            WHERE job_id=? AND kind=? AND status='pending'""", (lease, found["job_id"], found["kind"]))
    status = "suppressed"
    try:
        latest = conn.execute(_NOTICE_READ + """WHERE n.job_id=? AND n.kind=?
            AND n.status='sending' AND n.next_at=?""",
            (found["job_id"], found["kind"], lease)).fetchone()
        if (latest and latest["email"] == found["email"] and _notice_current(latest)
                and _notice_permission(conn, latest) and time() < lease):
            row = dict(latest)
            if row["kind"] == "delay":
                row["processing_status"] = _current_processing(row, time())
            if row["kind"] != "delay" or row["processing_status"] in ("delayed", "interrupted"):
                send(status_message(public_url, latest["email"], row))
                status = "sent"
    except DeliveryUncertain:
        status = "delivery_uncertain"
    except Exception:
        status = "failed" if found["attempts"] >= 2 else "pending"
    with conn:
        conn.execute("""UPDATE report_job_notices SET status=?,next_at=?
            WHERE job_id=? AND kind=? AND status='sending' AND next_at=?""",
            (status, time() + (60 if found["attempts"] == 0 else 180), found["job_id"], found["kind"], lease))
    return True
