import json
from unittest import TestCase
from unittest.mock import patch

from mail_delivery import attachment_source_fingerprint, report_attachment_authorized
import test_auto_report_email


class AttachmentAuthorizationTests(TestCase):
    def setUp(self):
        self.guard = patch.dict("os.environ", {
            "ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS": "true",
            "ATTENDX_PDF_EMAIL_AUTHORIZATIONS": "[]",
        })
        self.guard.start()
        self.addCleanup(self.guard.stop)
        self.source = {
            "behavior_source_id": "fixture",
            "cognitive_pdf_reference": {"kind": "signed_original", "fingerprint": "exact-file"},
            "assets": {"eeg": {"sha256": "fixture-eeg"}, "mri": {"sha256": "fixture-mri"}},
        }
        self.consent = {"auto_report_email":True,"age_group":"minor","subject":"other",
                        "guardian_permission":True,"child_assent":"yes","authorized_use":True,
                        "pdf_email_authorization": {"version":1,"owner":"owner","session":"session",
                            "recipient":"owner@example.invalid","scope":"verified_secondary_required"}}

    def authorized(self, consent=None, **changes):
        return report_attachment_authorized(self.consent if consent is None else consent,
            **({"owner":"owner","session_id":"session","recipient":"owner@example.invalid",
               "inputs":self.source} | changes))

    def test_guardian_or_data_use_opt_in_alone_never_grants_delivery(self):
        self.assertFalse(self.authorized())
        self.assertFalse(self.authorized({"adult_acknowledged":True,"research_use_authorized":True}))
        self.assertFalse(self.authorized({**self.consent,"pdf_email_authorization":{
            **self.consent["pdf_email_authorization"],"scope":"first_party"}}))

    def test_secondary_grant_is_recipient_source_assessment_scoped_and_expiring(self):
        grant = {"owner":"owner","session":"session","recipient":"owner@example.invalid",
                 "source_fingerprint":attachment_source_fingerprint(self.source),"evidence_reference":"fixture reference",
                 "document_delivery_authorized":True,"dataset_channel_authorized":True,"expires_at": 2_100_000_000}
        with patch.dict("os.environ",{"ATTENDX_PDF_EMAIL_AUTHORIZATIONS":json.dumps([grant])}):
            self.assertTrue(self.authorized())
            self.assertFalse(self.authorized(recipient="different@example.invalid"))
            self.assertFalse(self.authorized(owner="different"))
            self.assertFalse(self.authorized(session_id="different"))
            self.assertFalse(self.authorized(inputs={**self.source,"behavior_source_id":"different"}))
            self.assertFalse(self.authorized({**self.consent,"auto_report_email":False}))
        for field,value in [("expires_at",1),("dataset_channel_authorized",False),("document_delivery_authorized",False)]:
            with patch.dict("os.environ",{"ATTENDX_PDF_EMAIL_AUTHORIZATIONS":json.dumps([{**grant,field:value}])}):
                self.assertFalse(self.authorized())

    def test_first_party_requires_owned_same_assessment_browser_provenance(self):
        consent = {**self.consent,"pdf_email_authorization":{**self.consent["pdf_email_authorization"],
                                                             "scope":"first_party"}}
        fresh = {**self.source,"cognitive_pdf_reference":{
            "kind":"browser_attempt","source_id":"fixture","owner_user_id":"owner","origin_id":"session","session_id":"session"}}
        self.assertTrue(self.authorized(consent,inputs=fresh))
        self.assertFalse(self.authorized(consent,inputs={**fresh,"behavior":{
            "score_provenance":{"source_mode":"historical_hbn_participant_v1"}}}))
        self.assertFalse(self.authorized(consent,inputs={**fresh,"cognitive_pdf_reference":{
            **fresh["cognitive_pdf_reference"],"origin_id":"earlier-session"}}))
        self.assertFalse(self.authorized(consent))

    def test_explicit_minor_request_needs_real_scoped_grant_to_attach_in_worker(self):
        f=test_auto_report_email.AutoReportEmailTests("test_minor_cognitive_secure_link")
        self.addCleanup(f.doCleanups)
        f.setUp()
        from cognitive_mail import deliver_cognitive_next
        def setup(sid):
            patcher=patch.dict("os.environ",{"ATTENDX_PDF_EMAIL_AUTHORIZATIONS":json.dumps([
                {"owner":"owner","session":sid,"recipient":"owner@example.invalid",
                 "source_fingerprint":attachment_source_fingerprint({"cognitive_attempt_id":"test-"+sid}),
                 "evidence_reference":"verified synthetic fixture","document_delivery_authorized":True,
                 "dataset_channel_authorized":True,"expires_at":2_100_000_000}
            ])})
            patcher.start()
            self.addCleanup(patcher.stop)
        sid=f.finish_cognitive(age=14,pdf_email_authorized=True,before_finish=setup)
        with patch("cognitive_mail.send_email") as send:
            self.assertTrue(deliver_cognitive_next())
            self.assertFalse(deliver_cognitive_next())
            send.assert_called_once()
        msg=send.call_args.args[0]
        attachment,=msg.iter_attachments()
        self.assertEqual(attachment.get_filename(),"AttenDx-Cognitive-Assessment.pdf")
        self.assertNotIn("View Report",msg.get_body(("plain",)).get_content())
        self.assertEqual(attachment.get_payload(decode=True),
                         f.client.get("/api/assessment-sessions/"+sid+"/cognitive-pdf",headers=f.headers).content)

    def test_cognitive_preparation_restart_and_one_notice_then_attach(self):
        from contextlib import closing
        import auth
        from cognitive_mail import deliver_cognitive_next
        from report_lifecycle import deliver_notice_next

        f=test_auto_report_email.AutoReportEmailTests("test_minor_cognitive_secure_link")
        self.addCleanup(f.doCleanups)
        f.setUp()
        sid=f.finish_cognitive(pdf_email_authorized=True)

        class StoppedWorker(BaseException):
            pass

        with patch("pdf_delivery.saved_cognitive_pdf",side_effect=StoppedWorker()), patch("cognitive_mail.send_email") as send:
            with self.assertRaises(StoppedWorker):
                deliver_cognitive_next()
            send.assert_not_called()
        with closing(auth.db()) as db, db:
            state=db.execute("SELECT email_status,email_attempts,next_email_at FROM report_jobs").fetchone()
            self.assertEqual((state[0],state[1]),("pending",0))
            self.assertGreater(state[2],0)
            db.execute("UPDATE report_jobs SET next_email_at=0")
        with patch("pdf_delivery.saved_cognitive_pdf",side_effect=ValueError("fixture")), patch("cognitive_mail.send_email") as send:
            for _ in range(4):
                self.assertTrue(deliver_cognitive_next())
                with closing(auth.db()) as db, db:
                    db.execute("UPDATE report_jobs SET next_email_at=0")
            send.assert_not_called()
        notices=[]
        with closing(auth.db()) as db:
            self.assertTrue(deliver_notice_next(db,"https://example.invalid",notices.append))
            self.assertFalse(deliver_notice_next(db,"https://example.invalid",notices.append))
        notice,=notices
        self.assertIn(f"?cognitive-report={sid}&attempt=test-{sid}",notice.get_body(("plain",)).get_content())
        self.assertEqual(list(notice.iter_attachments()),[])
        completed=[]
        self.assertTrue(deliver_cognitive_next(sender=completed.append))
        self.assertFalse(deliver_cognitive_next(sender=completed.append))
        message,=completed
        self.assertEqual(len(list(message.iter_attachments())),1)
        with closing(auth.db()) as db:
            self.assertEqual(tuple(db.execute("SELECT email_status,email_attempts FROM report_jobs").fetchone()),("sent",1))
            self.assertEqual(tuple(db.execute("SELECT document_status,attachment_count FROM report_job_progress").fetchone()),("ready",1))

    def test_account_opt_out_after_queue_cancels_cognitive_notification(self):
        f=test_auto_report_email.AutoReportEmailTests("test_minor_cognitive_secure_link")
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.finish_cognitive(pdf_email_authorized=True)
        response=f.client.put("/api/auth/assessment-email-preference",headers=f.headers,json={"enabled":False})
        self.assertEqual(response.status_code,200,response.text)
        from cognitive_mail import deliver_cognitive_next
        with patch("cognitive_mail.send_email") as send:
            self.assertTrue(deliver_cognitive_next())
            self.assertFalse(deliver_cognitive_next())
            send.assert_not_called()
