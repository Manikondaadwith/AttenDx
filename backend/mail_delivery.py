"""Shared state transitions and protected links for report delivery."""
from email.message import EmailMessage
from html import escape
import hashlib
import json
import os
import time
from urllib.parse import urlencode

from fastapi import HTTPException

from mail_brand import add_branded_body

COGNITIVE_FILENAME = "AttenDx-Cognitive-Assessment.pdf"
MULTIMODAL_FILENAME = "AttenDx-Multimodal-Assessment.pdf"


def attachments_allowed():
    return os.getenv("ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS", "").strip().lower() == "true"


def _object(value):
    if isinstance(value, dict):
        return value
    try:
        value = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def record_pdf_email_authorization(conn, permission, *, owner, session_id, requested, first_party):
    """Bind an explicit intake request to the verified recipient, not a submitted address."""
    permission.pop("pdf_email_authorization", None)
    if requested is not True or not email_preference_enabled(permission):
        return
    row = conn.execute("SELECT email FROM users WHERE user_id=? AND email_verified=1", (owner,)).fetchone()
    if row:
        permission["pdf_email_authorization"] = {
            "version": 1, "owner": owner, "session": session_id, "recipient": row["email"].strip().lower(),
            "scope": "first_party" if first_party else "verified_secondary_required",
        }


def attachment_source_fingerprint(inputs):
    """Digest the server-persisted source lineage, not a caller's authorization assertion."""
    data = _object(inputs)
    if data.get("cognitive_attempt_id"):
        scope = {"cognitive_attempt_id": data["cognitive_attempt_id"]}
    else:
        reference = data.get("cognitive_pdf_reference")
        assets = data.get("assets")
        if not data.get("behavior_source_id") or not isinstance(assets, dict) or set(assets) != {"eeg", "mri"}:
            return None
        if any(not isinstance(x, dict) or not x.get("sha256") for x in assets.values()):
            return None
        scope = {
            "behavior_source_id": data["behavior_source_id"],
            "cognitive_pdf_reference": reference,
            "recordings": {modality: record["sha256"] for modality, record in assets.items()},
        }
    return hashlib.sha256(json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _verified_secondary_authorization(*, owner, session_id, recipient, inputs):
    # Only trusted deployment configuration may register documentary approval.
    # Match recipient, exact source, and current time; no generic dataset flag.
    expected = attachment_source_fingerprint(inputs)
    if not expected:
        return False
    try:
        grants = json.loads(os.getenv("ATTENDX_PDF_EMAIL_AUTHORIZATIONS", "[]"))
    except (TypeError, ValueError):
        return False
    if not isinstance(grants, list):
        return False
    for grant in grants:
        if (isinstance(grant, dict) and grant.get("owner") == owner and grant.get("session") == session_id
                and grant.get("recipient") == recipient and grant.get("source_fingerprint") == expected
                and grant.get("document_delivery_authorized") is True and grant.get("dataset_channel_authorized") is True
                and isinstance(grant.get("evidence_reference"), str) and grant["evidence_reference"].strip()
                and type(grant.get("expires_at")) is int and time.time() < grant["expires_at"]):
            return True
    return False


def report_attachment_authorized(consent, *, owner, session_id, recipient, inputs=None):
    """Authorize email attachment only for current verified, owner-scoped recipients."""
    if not (owner and session_id and isinstance(recipient, str) and recipient.strip()
            and attachments_allowed() and email_preference_enabled(consent)):
        return False
    recipient = recipient.strip().lower()
    request = _object(_object(consent).get("pdf_email_authorization"))
    if not (request.get("version") == 1 and request.get("owner") == owner
            and request.get("session") == session_id and request.get("recipient") == recipient):
        return False
    data = _object(inputs)
    reference = _object(data.get("cognitive_pdf_reference"))
    behavior = _object(data.get("behavior"))
    provenance = _object(behavior.get("score_provenance"))
    known_secondary = (provenance.get("source_mode") == "historical_hbn_participant_v1"
                       or reference.get("kind") == "signed_original")
    first_party_source = (bool(data.get("cognitive_attempt_id")) or
                          (not known_secondary and attachment_source_fingerprint(data) is not None
                           and reference.get("kind") == "browser_attempt"
                           and reference.get("source_id") == data.get("behavior_source_id")
                           and reference.get("owner_user_id") == owner
                           and reference.get("origin_id") == session_id
                           and reference.get("session_id") == session_id))
    if request.get("scope") == "first_party" and first_party_source:
        return True
    return _verified_secondary_authorization(owner=owner, session_id=session_id, recipient=recipient, inputs=data)


def attachment_eligible(**kwargs):
    """Compatibility wrapper: older caller flags alone never grant delivery."""
    if "consent" not in kwargs:
        return False
    consent = kwargs.pop("consent")
    return report_attachment_authorized(consent, **kwargs)


def email_preference_enabled(consent):
    """Legacy acknowledgments lacking a preference keep their stored mode."""
    if not isinstance(consent, (dict, str, type(None))):
        return False
    try:
        data = consent if isinstance(consent, dict) else json.loads(consent or "{}")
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
                        message_id=None, attempt_id=None, documents_unavailable=False):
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
    access = ("The PDF is not available yet. Sign in to AttenDx to view your completed report."
              if documents_unavailable else "Sign in to AttenDx to view your report.")
    if pdf is not None:
        if attachments:
            raise ValueError("Specify either a legacy single PDF or named attachments.")
        attachments = (("AttenDx-cognitive-report.pdf" if cognitive else "AttenDx-report.pdf", pdf),)
    attachment = (" The assessment PDFs are attached." if len(attachments) > 1 else
                  " The assessment PDF is attached." if attachments else "")
    attachment_only = cognitive and bool(attachments)
    plain = (f"{intro}{attachment}\n\n" if attachment_only else
             f"{intro} {access}{attachment}\n\nView Report: {view}\n\n")
    message.set_content(plain + "AttenDx · Research use only")
    def action(url, label):
        return (f'<a href="{escape(url, quote=True)}" style="display:inline-block;margin:0 8px 8px 0;'
                'padding:10px 16px;border:1px solid #883e20;border-radius:8px;'
                f'color:#883e20;text-decoration:none;font-weight:bold">{label}</a>')
    actions = "" if attachment_only else f"<p>{action(view, 'View Report')}</p><p>{access}</p>"
    add_branded_body(
        message, title, f"<p>{intro}{attachment}</p>{actions}<p>AttenDx · Research use only</p>"
    )
    for filename, content in attachments:
        message.add_attachment(content, maintype="application", subtype="pdf", filename=filename)
    return message
