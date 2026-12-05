from contextlib import ExitStack
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib
import json
import sys
import unittest
from unittest.mock import patch

from mail_delivery import DeliveryUncertain


OVERLAY = Path(__file__).resolve().parent.parent / "deployment" / "huggingface-overrides"


def load_probe():
    mail_spec = spec_from_file_location("gmail_transport", OVERLAY / "gmail_transport.py")
    module = module_from_spec(mail_spec)
    mail_spec.loader.exec_module(module)
    test_spec = spec_from_file_location("private_gmail_probe", OVERLAY / "gmail_probe.py")
    probe = module_from_spec(test_spec)
    with patch.dict(sys.modules, {"gmail_transport": module}):
        test_spec.loader.exec_module(probe)
    return probe


class GmailOperatorProbeTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.probe = load_probe()
        self.root = Path(stack.enter_context(TemporaryDirectory()))
        self.owner = "owner@example.invalid"
        self.now = 1_796_600_000
        self.arm = json.dumps({"recipient":self.owner, "issued_at":self.now, "expires_at":self.now + 600})
        self.environ = stack.enter_context(patch.dict("os.environ", {
            self.probe.ARM_ENV: self.arm,
            "GMAIL_FROM_EMAIL": self.owner,
            "ATTENDX_MAIL_TRANSPORT": "gmail_api",
            "ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS": "true",
            "ATTENDX_PUBLIC_APP_URL": "https://example.invalid",
        }, clear=True))
        stack.enter_context(patch.object(self.probe, "PROBE_ROOT", self.root))
        stack.enter_context(patch.object(self.probe.time, "time", return_value=self.now))
        self.mount = stack.enter_context(patch.object(Path, "is_mount", return_value=True))
        self.verified = stack.enter_context(patch.object(self.probe, "_owner_verified", return_value=True))
        self.send = stack.enter_context(patch.object(self.probe, "send_gmail"))

    @property
    def marker(self):
        return self.root / f".{self.probe.PROBE_ID}.json"

    def test_absent_invalid_or_stale_operator_arm_does_not_attempt(self):
        valid = json.loads(self.arm)
        for broken in (None, "", "irrelevant", '{"recipient":"not-email"}',
                       self.arm.replace('"recipient":', '"recipient":"another@example.invalid","recipient":'),
                       json.dumps({**valid, "expires_at":self.now - 1}),
                       json.dumps({**valid, "issued_at":self.now + 1}),
                       json.dumps({**valid, "issued_at":self.now - 1800}),
                       json.dumps({**valid, "expires_at":True})):
            with self.subTest(broken=broken):
                self.assertEqual(self.probe.run_gmail_probe(broken)["status"], "NOT_AUTHORIZED")
        self.verified.assert_not_called()
        self.send.assert_not_called()
        self.assertFalse(self.marker.exists())

    def test_startup_is_quiet_unarmed_and_spawns_one_independent_daemon_when_armed(self):
        with patch.object(self.probe, "Thread") as factory:
            self.environ.pop(self.probe.ARM_ENV, None)
            self.probe.start_armed_gmail_probe()
            factory.assert_not_called()
            self.environ[self.probe.ARM_ENV] = self.arm
            self.probe.start_armed_gmail_probe()
            factory.assert_called_once_with(target=self.probe._run_armed_probe,
                args=(self.arm,), name="attendx-operator-gmail-probe", daemon=True)
            factory.return_value.start.assert_called_once()
        self.send.assert_not_called()

    def test_status_log_never_discloses_recipient_or_arm_contents(self):
        with patch.object(self.probe, "run_gmail_probe", return_value={
            "status":"PROVIDER_ACCEPTED", "pdf_sha256":"synthetic fixture hash",
            "recipient":self.owner, "secret":self.arm,
        }), patch("builtins.print") as log:
            self.probe._run_armed_probe(self.arm)
        prefix, payload = log.call_args.args
        self.assertEqual(prefix, "ATTENDX_GMAIL_OPERATOR_PROBE")
        self.assertEqual(json.loads(payload), {
            "status":"PROVIDER_ACCEPTED", "pdf_sha256":"synthetic fixture hash",
        })

    def test_verified_sender_match_and_persistent_storage_are_required(self):
        with patch.dict(self.environ, {"GMAIL_FROM_EMAIL": "other@example.invalid"}):
            self.assertEqual(self.probe.run_gmail_probe(self.arm)["status"], "PRECONDITIONS_UNMET")
        self.verified.return_value = False
        self.assertEqual(self.probe.run_gmail_probe(self.arm)["status"], "PRECONDITIONS_UNMET")
        self.verified.return_value = True
        self.mount.return_value = False
        self.assertEqual(self.probe.run_gmail_probe(self.arm)["status"], "PRECONDITIONS_UNMET")
        self.send.assert_not_called()
        self.assertFalse(self.marker.exists())

    def test_exactly_one_call_including_after_fresh_process_and_sha_matches_mime(self):
        result = self.probe.run_gmail_probe(self.arm)
        self.assertEqual(result["status"], "PROVIDER_ACCEPTED")
        message = self.send.call_args.args[0]
        self.assertEqual(message["To"], self.owner)
        self.assertEqual(message["Subject"], self.probe.SUBJECT)
        body = message.get_body(preferencelist=("html",)).get_content()
        self.assertEqual(body.count('href="'), 1)
        self.assertIn('https://example.invalid/?workspace=history', body)
        self.assertNotIn('download=pdf', body)
        attachment, = message.iter_attachments()
        self.assertEqual(attachment.get_content_type(), "application/pdf")
        self.assertEqual(attachment.get_filename(), self.probe.FILENAME)
        bytes_ = attachment.get_payload(decode=True)
        self.assertTrue(bytes_.startswith(b"%PDF-"))
        self.assertTrue(bytes_.rstrip().endswith(b"%%EOF"))
        self.assertEqual(result["pdf_sha256"], hashlib.sha256(bytes_).hexdigest())
        self.assertEqual(json.loads(self.marker.read_text())["status"], "provider_accepted")
        fresh = load_probe()
        with patch.object(fresh, "PROBE_ROOT", self.root), patch.object(fresh, "_owner_verified", return_value=True), patch.object(fresh, "send_gmail") as second:
            self.assertEqual(fresh.run_gmail_probe(self.arm)["status"], "ALREADY_ATTEMPTED")
            second.assert_not_called()
        self.send.assert_called_once()

    def test_ambiguous_outcome_is_recorded_without_any_resend(self):
        self.send.side_effect = DeliveryUncertain()
        self.assertEqual(self.probe.run_gmail_probe(self.arm)["status"], "DELIVERY_UNCERTAIN")
        self.assertEqual(json.loads(self.marker.read_text())["status"], "delivery_uncertain")
        self.assertEqual(self.probe.run_gmail_probe(self.arm)["status"], "ALREADY_ATTEMPTED")
        self.send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
