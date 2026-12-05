"""One-time Gmail attachment diagnostic armed only in the private Space settings."""
from contextlib import closing
from email.message import EmailMessage
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
from threading import Thread
import time
from urllib.parse import urlsplit

from gmail_transport import send_gmail
from mail_brand import add_branded_body
from mail_delivery import DeliveryUncertain


PROBE_ID = "attendx-synthetic-pdf-202612"
PROBE_ROOT = Path("/data")
FILENAME = "AttenDx-operational-PDF-test.pdf"
SUBJECT = "AttenDx operational PDF delivery test"
BODY = ("This is a one-time AttenDx report delivery test. The attached PDF contains only synthetic test content. "
        "No assessment was created. No action is required. View Report opens the signed-in Analysis History.")
ARM_ENV = "ATTENDX_GMAIL_PROBE_ARM"
_SETTINGS_MAX_WINDOW = 1800
_LOG_FIELDS = ("status", "subject", "pdf_sha256", "filename", "attempted_at", "inbox_verified",
               "sent", "sent_again", "do_not_retry")


def _arm_recipient(config, now):
    if not isinstance(config, str) or not config or len(config) > 512:
        return None
    def unique_fields(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate settings")
        return result
    try:
        arm = json.loads(config, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        return None
    if not isinstance(arm, dict) or set(arm) != {"recipient", "issued_at", "expires_at"}:
        return None
    recipient, issued_at, expires_at = arm["recipient"], arm["issued_at"], arm["expires_at"]
    if not isinstance(recipient, str) or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", recipient):
        return None
    if (type(issued_at) is not int or type(expires_at) is not int or
            not 0 < issued_at <= now < expires_at <= issued_at + _SETTINGS_MAX_WINDOW):
        return None
    return recipient.lower()


def _owner_verified(address):
    from turso_adapter import Connection
    with closing(Connection()) as conn:
        row = conn.execute(
            "SELECT 1 FROM users WHERE lower(trim(email))=? AND email_verified=1 LIMIT 1",
            (address,),
        ).fetchone()
    return bool(row)


def _build_attachment():
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen.canvas import Canvas
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=letter, invariant=1)
    pdf.setTitle("AttenDx operational PDF delivery test")
    pdf.setFont("Helvetica-Bold", 20)
    pdf.drawString(54, 728, "AttenDx operational PDF delivery test")
    pdf.setFont("Helvetica", 12)
    pdf.drawString(54, 699, "SYNTHETIC TEST ONLY. This is not an assessment report.")
    pdf.drawString(54, 678, "No research measurements or participant information are present.")
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


def _message(owner, base, attachment):
    from html import escape
    view = f"{base}/?workspace=history"
    message = EmailMessage()
    message["To"] = owner
    message["Subject"] = SUBJECT
    message["Message-ID"] = f"<{PROBE_ID}@attendx.local>"
    message.set_content(f"{BODY}\n\nView Report: {view}\n")
    add_branded_body(
        message, SUBJECT,
        f'<p>{BODY}</p><p><a href="{escape(view, quote=True)}">View Report</a></p>',
    )
    message.add_attachment(attachment, maintype="application", subtype="pdf", filename=FILENAME)
    return message


def run_gmail_probe(config):
    now = time.time()
    owner = _arm_recipient(config, now)
    if owner is None:
        return {"status": "NOT_AUTHORIZED"}
    sender = os.getenv("GMAIL_FROM_EMAIL", "").strip().lower()
    if (sender != owner
            or os.getenv("ATTENDX_MAIL_TRANSPORT", "").strip().lower() != "gmail_api"
            or os.getenv("ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS", "").strip().lower() != "true"
            or not PROBE_ROOT.is_mount()):
        return {"status": "PRECONDITIONS_UNMET", "sent": False}
    try:
        base = os.getenv("ATTENDX_PUBLIC_APP_URL", "").strip().rstrip("/")
        parsed = urlsplit(base)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or not _owner_verified(owner)):
            return {"status": "PRECONDITIONS_UNMET", "sent": False}
        attachment = _build_attachment()
        message = _message(owner, base, attachment)
    except Exception:
        return {"status": "PREPARATION_FAILED", "sent": False}

    if _arm_recipient(config, time.time()) != owner:
        return {"status": "AUTHORIZATION_EXPIRED", "sent": False}

    # Persist an exclusive claim before the provider is called. Never auto-retry,
    # including after a restart or when the provider outcome was ambiguous.
    marker = PROBE_ROOT / f".{PROBE_ID}.json"
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        return {"status": "ALREADY_ATTEMPTED", "sent_again": False}
    except OSError:
        return {"status": "NO_DURABLE_CLAIM", "sent": False}

    digest = hashlib.sha256(attachment).hexdigest()
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        def record(state):
            out.seek(0)
            json.dump({"status": state, "attempted_at": int(now), "pdf_sha256": digest}, out)
            out.truncate()
            out.flush()
            os.fsync(out.fileno())

        try:
            record("claimed")
            dir_fd = os.open(PROBE_ROOT, os.O_DIRECTORY | os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            return {"status": "NO_DURABLE_CLAIM", "sent": False}

        if _arm_recipient(config, time.time()) != owner:
            record("authorization_expired")
            return {"status": "AUTHORIZATION_EXPIRED", "sent": False}
        try:
            send_gmail(message)
            status = "PROVIDER_ACCEPTED"
        except DeliveryUncertain:
            status = "DELIVERY_UNCERTAIN"
        except Exception:
            status = "DELIVERY_FAILED"
        try:
            record(status.lower())
        except OSError:
            return {"status": "OUTCOME_RECORD_FAILED", "do_not_retry": True, "pdf_sha256": digest}

    return {"status": status, "pdf_sha256": digest, "filename": FILENAME,
            "subject": SUBJECT, "attempted_at": int(now), "inbox_verified": False}


def _run_armed_probe(config):
    try:
        result = run_gmail_probe(config)
    except Exception:
        result = {"status": "UNEXPECTED_FAILURE", "do_not_retry": True}
    safe = {key: result[key] for key in _LOG_FIELDS if key in result}
    print("ATTENDX_GMAIL_OPERATOR_PROBE", json.dumps(safe), flush=True)


def start_armed_gmail_probe():
    """No startup thread, storage access, or provider contact unless explicitly armed."""
    config = os.getenv(ARM_ENV)
    if not config:
        return
    Thread(target=_run_armed_probe, args=(config,), name="attendx-operator-gmail-probe",
           daemon=True).start()
