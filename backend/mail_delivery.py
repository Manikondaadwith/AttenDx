"""Shared state transitions and protected links for report delivery."""
from email.message import EmailMessage
from html import escape
import json
import os
from urllib.parse import urlencode

from fastapi import HTTPException

from mail_brand import add_branded_body

COGNITIVE_FILENAME = "AttenDx-Cognitive-Assessment.pdf"
MULTIMODAL_FILENAME = "AttenDx-Multimodal-Assessment.pdf"


def attachments_allowed():
    return os.getenv("ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS", "").strip().lower() == "true"


def attachment_eligible(*, adult_self, opted_in=True):
    # General research/guardian permission is not consent to email a PDF.
    return adult_self and opted_in and attachments_allowed()


def email_preference_enabled(consent):
    """Legacy acknowledgments lacking a preference keep their stored mode."""
    try:
        data = json.loads(consent or "{}")
    except (TypeError, ValueError):
        return False
    return isinstance(data, dict) and data.get("auto_report_email", True) is True


def validated_pdfs(pdfs, *, maximum_bytes):
    if not pdfs or any(not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-") for pdf in pdfs):
        raise ValueError("Canonical report PDF unavailable.")
    if sum(map(len, pdfs)) > maximum_bytes:
        raise ValueError("Canonical report attachments exceed the size limit.")
    return pdfs


class DeliveryUncertain(HTTPException):
    def __init__(self):
        super().__init__(503, "Email delivery could not be confirmed. Check your inbox.")


def retire_expired_delivery(conn, kind, now):
    # The provider may already have accepted the message before the lease expired.
    conn.execute("""UPDATE report_jobs SET email_status='delivery_uncertain'
        WHERE kind=? AND status='completed' AND email_status='sending' AND next_email_at<=?""",
                 (kind, now))


def report_notification(base, address, report_id, *, cognitive=False, pdf=None, attachments=(),
                        message_id=None, attempt_id=None):
    """Build one owner-gated report link and the supplied canonical PDFs."""
    if not base:
        raise ValueError("A trusted HTTPS report URL is required.")
    query = {"cognitive-report" if cognitive else "analysis-report": report_id}
    if cognitive and attempt_id is not None:
        query["attempt"] = attempt_id
    view = f"{base}/?{urlencode(query)}"
    report_type = "cognitive" if cognitive else "multimodal"
    title = "Your AttenDx cognitive report is ready" if cognitive else "Your AttenDx report is ready"
    message = EmailMessage()
    message["To"] = address
    message["Subject"] = title
    message["Message-ID"] = f"<{message_id or report_id}@attendx.local>"
    intro = f"Your {report_type} assessment report is ready."
    access = "Sign in to AttenDx to view your report."
    if pdf is not None:
        if attachments:
            raise ValueError("Specify either a legacy single PDF or named attachments.")
        attachments = (("AttenDx-cognitive-report.pdf" if cognitive else "AttenDx-report.pdf", pdf),)
    attachment = (" The assessment PDFs are attached." if len(attachments) > 1 else
                  " The assessment PDF is attached." if attachments else "")
    message.set_content(
        f"{intro} {access}{attachment}\n\nView Report: {view}\n\n"
        "AttenDx · Research use only"
    )
    def action(url, label):
        return (f'<a href="{escape(url, quote=True)}" style="display:inline-block;margin:0 8px 8px 0;'
                'padding:10px 16px;border:1px solid #883e20;border-radius:8px;'
                f'color:#883e20;text-decoration:none;font-weight:bold">{label}</a>')
    add_branded_body(
        message, title,
        f"<p>{intro}</p><p>{action(view, 'View Report')}</p>"
        f"<p>{access}{attachment}</p><p>AttenDx · Research use only</p>",
    )
    for filename, content in attachments:
        message.add_attachment(content, maintype="application", subtype="pdf", filename=filename)
    return message
