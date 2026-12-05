"""Shared state transitions and protected links for report delivery."""
from email.message import EmailMessage
from html import escape
from urllib.parse import urlencode

from fastapi import HTTPException

from mail_brand import add_branded_body


class DeliveryUncertain(HTTPException):
    def __init__(self):
        super().__init__(503, "Email delivery could not be confirmed. Check your inbox.")


def retire_expired_delivery(conn, kind, now):
    # The provider may already have accepted the message before the lease expired.
    conn.execute("""UPDATE report_jobs SET email_status='delivery_uncertain'
        WHERE kind=? AND status='completed' AND email_status='sending' AND next_email_at<=?""",
                 (kind, now))


def report_notification(base, address, report_id, *, cognitive=False, pdf=None, message_id=None, attempt_id=None):
    """Build two app links; a signed-in owner still has to authorize each route."""
    if not base:
        raise ValueError("A trusted HTTPS report URL is required.")
    query = {"cognitive-report" if cognitive else "analysis-report": report_id}
    if cognitive and attempt_id is not None:
        query["attempt"] = attempt_id
    view = f"{base}/?{urlencode(query)}"
    download = f"{base}/?{urlencode({**query, 'download': 'pdf'})}"
    report_type = "cognitive" if cognitive else "multimodal"
    title = "Your AttenDx cognitive report is ready" if cognitive else "Your AttenDx report is ready"
    message = EmailMessage()
    message["To"] = address
    message["Subject"] = title
    message["Message-ID"] = f"<{message_id or report_id}@attendx.local>"
    intro = f"Your {report_type} assessment report is ready."
    access = "Sign in to AttenDx to open the report or download the PDF."
    attachment = " A copy of the PDF is attached." if pdf is not None else ""
    message.set_content(
        f"{intro} {access}{attachment}\n\nView Report: {view}\nDownload PDF: {download}\n\n"
        "AttenDx · Research use only"
    )
    def action(url, label):
        return (f'<a href="{escape(url, quote=True)}" style="display:inline-block;margin:0 8px 8px 0;'
                'padding:10px 16px;border:1px solid #883e20;border-radius:8px;'
                f'color:#883e20;text-decoration:none;font-weight:bold">{label}</a>')
    add_branded_body(
        message, title,
        f"<p>{intro}</p><p>{action(view, 'View Report')}{action(download, 'Download PDF')}</p>"
        f"<p>{access}{attachment}</p><p>AttenDx · Research use only</p>",
    )
    if pdf is not None:
        message.add_attachment(pdf, maintype="application", subtype="pdf",
                               filename="AttenDx-cognitive-report.pdf" if cognitive else "AttenDx-report.pdf")
    return message
