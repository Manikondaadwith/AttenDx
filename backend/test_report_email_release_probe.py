"""Synthetic tests only: no provider calls, remote rows or credentials."""
from contextlib import closing
import importlib.util
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from email import policy
from email.parser import BytesParser
import json
import sys

import auth

OVERLAY = Path(__file__).resolve().parents[1] / "deployment/huggingface-overrides"
sys.path.append(str(OVERLAY))
spec = importlib.util.spec_from_file_location("report_email_release_probe", OVERLAY / "report_email_release_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ReportEmailReleaseProbeTests(unittest.TestCase):
    def test_fixture_worker_round_trip_both_kinds_and_marker(self):
        address = "owner@example.invalid"
        for kind in sorted(probe.KINDS):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as folder:
                seen = []
                def capture(message, evidence):
                    msg = BytesParser(policy=policy.default).parsebytes(message.as_bytes())
                    self.assertTrue(str(msg["Subject"]).startswith(probe.TAG))
                    self.assertIn(probe.NOTICE, msg.get_body(("plain",)).get_content())
                    self.assertEqual(len(list(msg.iter_attachments())), 1 if kind == "cognitive" else 2)
                    self.assertEqual(len(evidence["attachment_sha256"]), 1 if kind == "cognitive" else 2)
                    seen.append(msg)
                with patch.object(auth,"DB_PATH",Path(folder) / "isolated.sqlite"), patch.dict("os.environ", {
                        "ATTENDX_PUBLIC_APP_URL":"https://example.invalid", "ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS":"true"}):
                    result = probe._process_fixture(kind, address, capture)
                    self.assertEqual(len(seen),1)
                    self.assertEqual(result["status"],"sent")
                    self.assertEqual(result["mode"],"pdf_attachment")
                    self.assertEqual(result["attempts"],1)
                    with closing(auth.db()) as conn:
                        self.assertEqual(conn.execute("SELECT count(*) FROM users").fetchone()[0], 1)

    def test_claim_is_exclusive_and_contains_no_recipient(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(probe,"ROOT",Path(folder)):
            probe._durable_claim("cognitive", {"state":"claimed"})
            with self.assertRaises(FileExistsError):
                probe._durable_claim("cognitive", {"state":"claimed"})
            self.assertEqual(json.loads(next(Path(folder).iterdir()).read_text()), {"state":"claimed"})
            with self.assertRaises(ValueError):
                probe._durable_claim("../anything", {})

    def test_expired_and_mismatched_arms_fail_closed(self):
        now = int(time.time())
        address = "owner@example.invalid"
        config = {"recipient":address,"issued_at":now-1,"expires_at":now+60}
        with patch.object(probe.Path,"is_mount",return_value=True), patch.dict("os.environ", {
                "GMAIL_FROM_EMAIL":address,"ATTENDX_MAIL_TRANSPORT":"gmail_api",
                "ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS":"true","ATTENDX_PUBLIC_APP_URL":"https://atten-dx.vercel.app"}):
            self.assertEqual(probe.allowed(json.dumps(config)), address)
            for invalid in ({**config,"expires_at":now}, {**config,"recipient":"other@example.invalid"},
                            {**config,"expires_at":now+1800}, {**config,"anything":True}):
                self.assertIsNone(probe.allowed(json.dumps(invalid)))
