"""Persistent multimodal worker tests; no provider calls or participant data."""
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import Mock, patch

import auth
from mail_delivery import DeliveryUncertain, report_attachment_authorized
import report_jobs
import report_lifecycle as lifecycle

PUBLIC_URL = "https://attendx.example.invalid"
ADDRESS = "owner@example.invalid"
PRIVATE_ERROR = "untrusted diagnostic should not leave backend /private/path secret fake-credential"
ATTACHMENTS = (("AttenDx-Multimodal-Assessment.pdf", b"%PDF-1.4\nCombined fixture\n%%EOF"),
               ("AttenDx-Cognitive-Assessment.pdf", b"%PDF-1.4\nCognitive fixture\n%%EOF"))


class JobNotificationTests(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        directory = resources.enter_context(TemporaryDirectory())
        resources.enter_context(patch.object(auth, "DB_PATH", Path(directory) / "test.db"))
        resources.enter_context(patch.dict("os.environ", {
            "ATTENDX_PUBLIC_APP_URL": PUBLIC_URL, "ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS": "true",
        }))
        self.now = time()
        with closing(auth.db()) as conn, conn:
            conn.execute("INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES(?,?,?,?,?,?)",
                         (ADDRESS, "Fixture", "userprofile", "", 1, "owner"))
        self.send = Mock()

    def seed(self, job_id="job", *, status="queued", phase="queued", elapsed=0, lease=0,
             submission=True, mode="pdf_attachment"):
        session = "session-" + job_id
        participant = "participant-" + job_id
        stamp = datetime.fromtimestamp(self.now-elapsed, timezone.utc).isoformat()
        consent = {"auto_report_email":True, "pdf_email_authorization":{
            "version":1, "owner":"owner", "session":session, "recipient":ADDRESS, "scope":"first_party",
        }}
        attempt = "attempt-" + job_id
        source = "browser-proxy-" + attempt
        snapshot = {"session_id":session, "participant_id":participant, "behavior_source_id":source,
                    "assets":{"eeg":{"sha256":"1"*64}, "mri":{"sha256":"2"*64}},
                    "behavior":{"score_provenance":{"kind":"browser_task_proxy_v1"}},
                    "cognitive_pdf_reference":{
                        "kind":"browser_attempt", "source_id":source, "attempt_id":attempt,
                        "owner_user_id":"owner", "origin_id":session, "session_id":session,
                        "participant_id":participant, "origin_participant_id":participant,
                    }}
        self.assertTrue(report_attachment_authorized(consent, owner="owner", session_id=session,
                                                     recipient=ADDRESS, inputs=snapshot))
        self.assertFalse(report_attachment_authorized(consent, owner="owner", session_id=session,
            recipient=ADDRESS, inputs={**snapshot, "behavior_source_id":"different"}))
        with closing(auth.db()) as conn, conn:
            conn.execute("""INSERT INTO participants(participant_id,owner_user_id,created_at) VALUES(?,?,?)""",
                         (participant,"owner",1))
            conn.execute("""INSERT INTO assessment_sessions(session_id,owner_user_id,participant_id,status,
                session_date,analysis_type,consent_status,consent_data_json,created_at,updated_at)
                VALUES(?,?,?,?,'2026-12-09','multimodal','acknowledged',?,1,1)""",
                (session,"owner",participant,"completed" if status=="completed" else "in_progress",json.dumps(consent)))
            conn.execute("""INSERT INTO multimodal_intake(session_id,subject,age,sex_male,use,email_delivery)
                VALUES(?,'self',21,1,'new',?)""", (session,mode))
            conn.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,
                kind,status,phase,lease_until,email_status,email_delivery,error)
                VALUES(?,?,?,?,?,?,'multimodal',?,?,?, 'disabled',?,?)""",
                (job_id,session,"owner",job_id,json.dumps(snapshot),stamp,status,phase,lease,mode,PRIVATE_ERROR))
            if submission:
                lifecycle.record_submission(conn,job_id,self.now-elapsed)
        if status == "completed":
            self.complete(job_id)
        return session

    def complete(self, job_id="job"):
        session, participant = "session-"+job_id, "participant-"+job_id
        with closing(auth.db()) as conn, conn:
            conn.execute("""INSERT INTO analysis_runs(run_id,owner_user_id,participant_id,session_id,status,started_at)
                VALUES(?,'owner',?,?,'completed','1')""", (job_id,participant,session))
            conn.execute("""INSERT INTO classification_reports(report_id,run_id,owner_user_id,participant_id,session_id,
                model_version,created_at,report_json) VALUES(?,?,'owner',?,?,'frozen-fixture','1','{}')""",
                ("report-"+job_id,job_id,participant,session))
            conn.execute("""UPDATE report_jobs SET status='completed',phase='completed',report_id=?,email_status='pending'
                WHERE job_id=?""", ("report-"+job_id,job_id))
            conn.execute("UPDATE assessment_sessions SET status='completed' WHERE session_id=?", (session,))

    def notices(self):
        with closing(auth.db()) as conn:
            return lifecycle.deliver_notice_next(conn,PUBLIC_URL,self.send)

    def completion(self):
        with (closing(auth.db()) as conn, patch.object(report_jobs,"send_email",self.send),
              patch.object(report_jobs,"report_mail_attachments",return_value=ATTACHMENTS)):
            return report_jobs.deliver_next(conn)

    def notice_state(self, kind, job_id="job"):
        with closing(auth.db()) as conn:
            return conn.execute("SELECT status FROM report_job_notices WHERE job_id=? AND kind=?",(job_id,kind)).fetchone()[0]

    def message(self):
        return BytesParser(policy=policy.default).parsebytes(self.send.call_args.args[0].as_bytes())

    def test_queued_deadline_and_follow_on_completion_are_restart_safe(self):
        self.seed(elapsed=lifecycle.QUEUE_DELAY+10)
        self.assertTrue(self.notices())
        msg = self.message()
        plain = msg.get_body(("plain",)).get_content()
        self.assertIn("Analysis still queued",plain)
        self.assertIn("?analysis-job=job",plain)
        self.assertFalse(list(msg.iter_attachments()))
        self.assertFalse(self.notices())  # new SQLite connection per pass (restart-like)
        self.assertEqual(self.notice_state("delay"),"sent")
        self.complete()
        self.assertTrue(self.completion())
        self.assertFalse(self.completion())
        self.assertEqual(self.send.call_count,2)
        done = self.message()
        self.assertEqual([x.get_filename() for x in done.iter_attachments()],[x[0] for x in ATTACHMENTS])
        with closing(auth.db()) as conn:
            row = conn.execute("SELECT * FROM report_jobs WHERE job_id='job'").fetchone()
            public = report_jobs.public_job(row, conn)
            self.assertEqual((public["processing_status"],public["document_status"],public["email_attachment_count"]),
                             ("completed","ready",2))

    def test_healthy_long_mri_is_not_failed_or_reported_as_interrupted(self):
        self.seed(status="running",phase="preprocessing_mri",elapsed=90*60,lease=self.now+300)
        self.assertFalse(self.notices())
        self.send.assert_not_called()
        with closing(auth.db()) as conn:
            row = conn.execute("SELECT * FROM report_jobs WHERE job_id='job'").fetchone()
            self.assertEqual(report_jobs.public_job(row,conn)["processing_status"],"processing")
            with conn:
                conn.execute("UPDATE report_jobs SET lease_until=? WHERE job_id='job'",(self.now-120,))
        self.assertTrue(self.notices())
        self.assertIn("Processing interrupted",self.message().get_body(("plain",)).get_content())
        self.assertFalse(self.notices())
        with closing(auth.db()) as c:
            self.assertEqual(c.execute("SELECT status FROM report_jobs").fetchone()[0],"running")

    def test_active_processing_beyond_phase_budget_is_delayed_not_terminal(self):
        self.seed(status="running",phase="preprocessing_eeg",
                  elapsed=lifecycle.PHASE_DELAYS["preprocessing_eeg"]+60,lease=self.now+300)
        self.assertTrue(self.notices())
        plain = self.message().get_body(("plain",)).get_content()
        self.assertIn("Status: Analysis delayed",plain)
        self.assertNotIn("Processing interrupted",plain)
        self.assertFalse(self.notices())

    def test_worker_marks_graceful_interruption_and_records_phase_change(self):
        from scientific_worker import ScientificInterrupted

        self.seed()

        def interrupt(snapshot, heartbeat, stopped):
            self.assertTrue(heartbeat("preprocessing_mri"))
            with closing(auth.db()) as conn:
                persisted = conn.execute("SELECT phase_started_at FROM report_job_progress").fetchone()[0]
                self.assertGreaterEqual(persisted,self.now)
            raise ScientificInterrupted()

        with closing(auth.db()) as conn, patch("scientific_worker.run_scientific",side_effect=interrupt):
            self.assertTrue(report_jobs.run_next(conn))
            job = conn.execute("SELECT status,phase,lease_until FROM report_jobs").fetchone()
            self.assertEqual(tuple(job),("queued","queued",0))
            with conn:
                conn.execute("UPDATE report_job_progress SET interrupted_at=?",(self.now-120,))
        self.assertTrue(self.notices())
        self.assertIn("Processing interrupted",self.message().get_body(("plain",)).get_content())

    def test_terminal_failure_explains_safe_phase_without_diagnostics(self):
        self.seed(status="failed",phase="preprocessing_mri")
        self.assertTrue(self.notices())
        plain = self.message().get_body(("plain",)).get_content()
        self.assertIn("Assessment reference: session-job",plain)
        self.assertIn("MRI recording could not be processed",plain)
        self.assertNotIn(PRIVATE_ERROR,plain)
        self.assertFalse(list(self.message().iter_attachments()))
        self.assertFalse(self.notices())
        self.assertEqual(self.notice_state("failed"),"sent")

    def test_historical_and_disabled_are_never_notified(self):
        self.seed(job_id="historic",status="failed",phase="validating",submission=False)
        self.seed(job_id="disabled",status="failed",phase="validating",mode="disabled")
        self.seed(job_id="account-opted-out",status="failed")
        with closing(auth.db()) as conn, conn:
            conn.execute("INSERT INTO account_email_preferences VALUES('owner',0)")
        self.assertTrue(self.notices())
        self.assertFalse(self.notices())
        self.assertEqual(self.notice_state("failed","account-opted-out"),"suppressed")
        self.send.assert_not_called()

    def test_pdf_failure_preserves_completed_science_informs_then_sends_both(self):
        self.seed(status="completed",phase="completed")
        with (patch.object(report_jobs,"PDF_RETRY_DELAYS",(0,0,0,0,0)),
              patch.object(report_jobs,"send_email",self.send),
              patch.object(report_jobs,"report_mail_attachments",side_effect=ValueError("renderer"))):
            for _ in range(3):
                with closing(auth.db()) as conn:
                    self.assertTrue(report_jobs.deliver_next(conn))
            self.send.assert_not_called()
        self.assertTrue(self.notices())
        fallback = self.message()
        self.assertFalse(list(fallback.iter_attachments()))
        self.assertIn("?analysis-report=report-job",fallback.get_body(("plain",)).get_content())
        self.assertTrue(self.completion())
        self.assertEqual(self.send.call_count,2)
        self.assertEqual(len(list(self.message().iter_attachments())),2)
        self.assertFalse(self.notices())
        self.assertFalse(self.completion())

    def test_pdf_retry_budget_exhaustion_and_explicit_retry_keep_science(self):
        self.seed(status="completed",phase="completed")
        with (patch.object(report_jobs,"PDF_RETRY_DELAYS",(0,)), patch.object(report_jobs,"send_email",self.send),
              patch.object(report_jobs,"report_mail_attachments",side_effect=ValueError("renderer"))):
            for _ in range(2):
                with closing(auth.db()) as conn:
                    self.assertTrue(report_jobs.deliver_next(conn))
            self.send.assert_not_called()
        with closing(auth.db()) as conn, conn:
            row = conn.execute("SELECT * FROM report_jobs").fetchone()
            self.assertEqual((row["status"],row["email_status"]),("completed","failed"))
            self.assertEqual(report_jobs.public_job(row,conn)["document_status"],"unavailable")
            conn.execute("UPDATE report_jobs SET email_status='pending',next_email_at=0")
            lifecycle.reset_documents_for_retry(conn,"session-job","owner")
            self.assertEqual(conn.execute("SELECT document_attempts FROM report_job_progress").fetchone()[0],0)
        self.assertTrue(self.completion())

    def test_size_limit_uses_one_protected_link_without_document_retries(self):
        self.seed(status="completed", phase="completed")
        with (
            closing(auth.db()) as conn,
            patch.object(report_jobs, "report_mail_attachments",
                         side_effect=report_jobs.ReportMailSizeLimit()),
        ):
            self.assertTrue(report_jobs.deliver_next(conn, sender=self.send))
            row = conn.execute("SELECT * FROM report_jobs").fetchone()
            self.assertEqual((row["email_status"], row["email_delivery"]), ("sent", "secure_link"))
            self.assertEqual(report_jobs.public_job(row, conn)["document_status"], "ready")
            self.assertIsNone(conn.execute("SELECT 1 FROM report_job_notices").fetchone())
        self.assertFalse(list(self.message().iter_attachments()))
        self.assertIn("?analysis-report=report-job", self.message().get_body(("plain",)).get_content())

    def test_expired_document_claim_retries_but_expired_provider_claim_does_not(self):
        self.seed(status="completed",phase="completed")
        with closing(auth.db()) as conn, conn:
            conn.execute("UPDATE report_jobs SET next_email_at=?",(self.now-1,))
        self.assertTrue(self.completion())
        with closing(auth.db()) as conn, conn:
            conn.execute("UPDATE report_jobs SET email_status='sending',next_email_at=0")
        self.assertFalse(self.completion())
        with closing(auth.db()) as conn:
            self.assertEqual(conn.execute("SELECT email_status FROM report_jobs").fetchone()[0],"delivery_uncertain")
        self.send.assert_called_once()

    def test_transport_error_retries_but_uncertain_provider_does_not(self):
        self.seed(status="completed",phase="completed")
        self.send.side_effect = [RuntimeError("definite"), DeliveryUncertain()]
        self.assertTrue(self.completion())
        with closing(auth.db()) as conn, conn:
            row = conn.execute("SELECT status,email_status,email_attempts FROM report_jobs").fetchone()
            self.assertEqual(tuple(row),("completed","pending",1))
            conn.execute("UPDATE report_jobs SET next_email_at=0")
        self.assertTrue(self.completion())
        self.assertFalse(self.completion())
        with closing(auth.db()) as conn:
            self.assertEqual(conn.execute("SELECT email_status FROM report_jobs").fetchone()[0],"delivery_uncertain")
        self.assertEqual(self.send.call_count,2)

    def test_account_opt_out_during_pdf_preparation_prevents_completion_email(self):
        self.seed(status="completed",phase="completed")

        def prepare(*unused):
            with closing(auth.db()) as conn, conn:
                conn.execute("INSERT INTO account_email_preferences VALUES('owner',0)")
            return ATTACHMENTS

        with (closing(auth.db()) as conn, patch.object(report_jobs,"send_email",self.send),
              patch.object(report_jobs,"report_mail_attachments",side_effect=prepare)):
            self.assertTrue(report_jobs.deliver_next(conn))
            self.assertFalse(report_jobs.deliver_next(conn))
            self.assertEqual(conn.execute("SELECT email_status FROM report_jobs").fetchone()[0],"disabled")
        self.send.assert_not_called()

    def test_notice_uncertainty_and_expired_claim_do_not_redeliver(self):
        self.seed(status="failed")
        self.send.side_effect = DeliveryUncertain()
        self.assertTrue(self.notices())
        self.assertEqual(self.notice_state("failed"),"delivery_uncertain")
        self.assertFalse(self.notices())
        with closing(auth.db()) as conn, conn:
            conn.execute("UPDATE report_job_notices SET status='sending',next_at=0")
        self.assertFalse(self.notices())
        self.send.assert_called_once()
