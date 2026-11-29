"""Shared state transitions for report delivery."""
from fastapi import HTTPException


class DeliveryUncertain(HTTPException):
    def __init__(self):
        super().__init__(503, "Email delivery could not be confirmed. Check your inbox.")


def retire_expired_delivery(conn, kind, now):
    # The provider may already have accepted the message before the lease expired.
    conn.execute("""UPDATE report_jobs SET email_status='delivery_uncertain'
        WHERE kind=? AND status='completed' AND email_status='sending' AND next_email_at<=?""",
                 (kind, now))
