"""Optional HTTPS transport for an operator-authorized Gmail sender."""
import base64
import logging
import os
from email import policy
from email.message import EmailMessage

import httpx
from fastapi import HTTPException
from mail_delivery import DeliveryUncertain

log = logging.getLogger("attendx.mail")


def send_gmail(message: EmailMessage):
    settings = {key: os.getenv(key, "").strip() for key in (
        "GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN", "GMAIL_FROM_EMAIL")}
    if not all(settings.values()):
        raise HTTPException(503, "Email verification is not configured on this server. Contact the administrator.")
    # Reports can contain sensitive research data; explicit operator opt-in is required.
    if any(message.iter_attachments()) and os.getenv("ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS", "").lower() != "true":
        raise HTTPException(503, "Email attachment delivery is not enabled on this server.")
    if "From" in message:
        message.replace_header("From", settings["GMAIL_FROM_EMAIL"])
    else:
        message["From"] = settings["GMAIL_FROM_EMAIL"]
    try:
        with httpx.Client(timeout=20.0) as client:
            token = client.post("https://oauth2.googleapis.com/token", data={
                "client_id": settings["GMAIL_CLIENT_ID"],
                "client_secret": settings["GMAIL_CLIENT_SECRET"],
                "refresh_token": settings["GMAIL_REFRESH_TOKEN"],
                "grant_type": "refresh_token",
            })
            token.raise_for_status()
            access = token.json()["access_token"]
            if not isinstance(access, str) or not access:
                raise ValueError("Missing access token")
            raw = base64.urlsafe_b64encode(message.as_bytes(policy=policy.SMTP)).decode("ascii")
            try:
                response = client.post("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
                    headers={"Authorization": f"Bearer {access}"}, json={"raw": raw})
                response.raise_for_status()
                if not response.json().get("id"):
                    raise ValueError("Missing message ID")
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
                raise
            except httpx.HTTPStatusError as error:
                if error.response.status_code < 500:
                    raise
                raise DeliveryUncertain() from None
            except (httpx.TransportError, ValueError, AttributeError):
                raise DeliveryUncertain() from None
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as error:
        # Do not log tokens, recipient, message contents, or provider response bodies.
        log.warning("Gmail delivery failed (%s)", type(error).__name__)
        raise HTTPException(503, "Email could not be sent. Please try again shortly.") from None
