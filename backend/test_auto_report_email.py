from contextlib import closing, ExitStack
from email import policy
from email.parser import BytesParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
import auth, main, cognitive_mail, report_jobs

class AutoReportEmailTests(unittest.TestCase):
    def setUp(self):
        stack=ExitStack();self.addCleanup(stack.close)
        directory=Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(auth,'DB_PATH',directory/'test.sqlite'))
        stack.enter_context(patch.dict('os.environ',{'AUTH_TOKEN_SECRET':'fixture-secret-not-production','ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS':'true','ATTENDX_PUBLIC_APP_URL':'https://example.invalid'}))
        with closing(auth.db()) as c,c:
            for owner in ('owner','other'):
                c.execute('INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES(?,?,?,?,?,?)',(owner+'@example.invalid',owner,'PT-'+owner,'',1,owner))
        self.client=stack.enter_context(closing(TestClient(main.app)))
        self.headers={'Authorization':'Bearer '+auth.token_for('owner@example.invalid','owner','PT-owner')}
    def finish_cognitive(self, auto=None, age=18, pdf_email_authorized=False, before_finish=None):
        preference={} if auto is None else {"auto_report_email":auto}
        s=self.client.post('/api/workspace-analyses',headers=self.headers,json={'analysis_type':'cognitive','cognitive_acknowledged':True,'cognitive_age':age,'guardian_acknowledged':True,'child_assent':True,'authorized_use':True,'pdf_email_authorized':pdf_email_authorized,**preference}).json()
        if before_finish is not None:
            before_finish(s["session_id"])
        events=[dict(task_name='saat',condition=condition,trial_index=i,is_scored=True,trial_valid=True,stimulus_position='upper' if i<=targets else 'lower') for condition,targets in [('sustained_attention',28),('inhibitory_control',12)] for i in range(1,41)] + [dict(task_name=task,trial_index=i,is_scored=True,trial_valid=True) for task,count in [('flanker',20),('card_sort',16)] for i in range(1,count+1)]
        attempt=dict(session_id='test-'+s['session_id'],assessment_session_id=s['session_id'],participant_id=s['participant_id'],task_version=report_jobs.FOCUS_VERSION,status='completed',started_at='2026-11-27T10:00:00Z',completed_at='2026-11-27T10:04:00Z',data={'events':events,'task_summaries':{'flanker':{'attendx_flanker_accuracy_overall':1}}})
        for _ in range(2):
            r=self.client.post('/api/behavioral-sessions',headers=self.headers,json=attempt);self.assertEqual(r.status_code,200,r.text)
            self.assertIsNone(r.json()["task_summaries"]["flanker"]["attendx_flanker_accuracy_overall"])
        return s['session_id']
    def test_authorized_mail_same_pdf_single_queue(self):
        sid=self.finish_cognitive(pdf_email_authorized=True)
        with closing(auth.db()) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM report_jobs WHERE kind='cognitive_mail'").fetchone()[0],1)
        pdf=self.client.get('/api/assessment-sessions/'+sid+'/cognitive-pdf',headers=self.headers).content
        with patch.object(cognitive_mail,'send_email') as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next());self.assertFalse(cognitive_mail.deliver_cognitive_next());send.assert_called_once()
            msg=BytesParser(policy=policy.default).parsebytes(send.call_args.args[0].as_bytes())
            self.assertEqual(msg['To'],'owner@example.invalid')
            attachment, = list(msg.iter_attachments())
            self.assertNotIn("View Report",msg.get_body(("plain",)).get_content())
            self.assertNotIn("View Report",msg.get_body(("html",)).get_content())
            self.assertEqual(attachment.get_filename(), "AttenDx-Cognitive-Assessment.pdf")
            self.assertEqual(attachment.get_payload(decode=True),pdf)
        self.assertEqual(self.client.get('/api/assessment-sessions/'+sid,headers=self.headers).json()['analysis_job']['email_status'],'sent')
    def test_disabled_and_other_participant(self):
        self.finish_cognitive(False)
        with closing(auth.db()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM report_jobs').fetchone()[0],0)
        for subject,age,expected in [('self',18,'secure_link'),('other',18,'secure_link'),('self',16,'secure_link'),('other',16,'secure_link')]:
            sid=self.client.post('/api/workspace-analyses',headers=self.headers,json={'analysis_type':'multimodal'}).json()['session_id']
            r=self.client.put('/api/multimodal/'+sid+'/details',headers=self.headers,json={'subject':subject,'age':age,'sex_male':1,'use':'new','adult_permission':True,'guardian_permission':True,'assent':True,'authorized_use':True,'auto_report_email':True})
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['email_delivery'],expected)
    def test_minor_cognitive_secure_link(self):
        sid=self.finish_cognitive(age=13)
        with patch.object(cognitive_mail,'send_email') as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next());self.assertFalse(cognitive_mail.deliver_cognitive_next());send.assert_called_once()
            msg=send.call_args.args[0];self.assertEqual(msg['To'],'owner@example.invalid');self.assertEqual(list(msg.iter_attachments()),[])
            plain=msg.get_body(('plain',)).get_content()
            self.assertIn(f'View Report: https://example.invalid/?cognitive-report={sid}&attempt=test-{sid}',plain)
            self.assertNotIn('Download PDF',plain)
            self.assertNotIn('download=pdf',plain)
    def test_permission_recheck(self):
        sid=self.finish_cognitive()
        with closing(auth.db()) as c,c:c.execute("UPDATE assessment_sessions SET consent_data_json='{}' WHERE session_id=?",(sid,))
        with patch.object(cognitive_mail,'send_email') as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next());send.assert_not_called()
        with closing(auth.db()) as c:self.assertEqual(c.execute('SELECT email_status FROM report_jobs').fetchone()[0],'disabled')
    def test_retry_is_bounded(self):
        self.finish_cognitive()
        with patch.object(cognitive_mail,'send_email',side_effect=RuntimeError('synthetic failure')) as send:
            for _ in range(3):
                self.assertTrue(cognitive_mail.deliver_cognitive_next())
                with closing(auth.db()) as c,c:c.execute('UPDATE report_jobs SET next_email_at=0')
            self.assertFalse(cognitive_mail.deliver_cognitive_next());self.assertEqual(send.call_count,3)
        with closing(auth.db()) as c:self.assertEqual(c.execute('SELECT email_status FROM report_jobs').fetchone()[0],'failed')
    def test_retry_is_owned_and_uncertain_delivery_is_never_retried(self):
        sid = self.finish_cognitive()
        route = f"/api/assessment-sessions/{sid}/cognitive-email/retry"
        with closing(auth.db()) as conn, conn:
            conn.execute("UPDATE report_jobs SET email_status='failed',email_attempts=3")
        other = {"Authorization": "Bearer " + auth.token_for("other@example.invalid", "other", "PT-other")}
        self.assertEqual(self.client.post(route, headers=other).status_code, 404)
        self.assertEqual(self.client.post(route, headers=self.headers).status_code, 200)
        self.assertEqual(self.client.post(route, headers=self.headers).status_code, 404)
        with closing(auth.db()) as conn, conn:
            self.assertEqual(tuple(conn.execute("SELECT email_status,email_attempts FROM report_jobs").fetchone()),
                             ("pending", 0))
            conn.execute("UPDATE report_jobs SET email_status='sending',next_email_at=0")
        with patch.object(cognitive_mail, "send_email") as send:
            self.assertFalse(cognitive_mail.deliver_cognitive_next())
            send.assert_not_called()
        with closing(auth.db()) as conn:
            self.assertEqual(conn.execute("SELECT email_status FROM report_jobs").fetchone()[0], "delivery_uncertain")
        self.assertEqual(self.client.post(route, headers=self.headers).status_code, 404)

    def test_uncertain_provider_response_is_distinguished_from_definite_failure(self):
        from mail_delivery import DeliveryUncertain

        self.finish_cognitive()
        with patch.object(cognitive_mail, "send_email", side_effect=DeliveryUncertain()) as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next())
            self.assertFalse(cognitive_mail.deliver_cognitive_next())
            send.assert_called_once()
        with closing(auth.db()) as conn:
            self.assertEqual(conn.execute("SELECT email_status FROM report_jobs").fetchone()[0], "delivery_uncertain")

    def test_multimodal_default_and_existing_explicit_opt_out(self):
        session=self.client.post('/api/workspace-analyses',headers=self.headers,json={'analysis_type':'multimodal'}).json()['session_id']
        route=f'/api/multimodal/{session}/details'
        details={'subject':'self','age':18,'sex_male':1,'use':'new','adult_permission':True}
        self.assertEqual(self.client.put(route,headers=self.headers,json=details).json()['email_delivery'],'secure_link')
        self.assertEqual(self.client.put(route,headers=self.headers,json={**details,'pdf_email_authorized':True}).json()['email_delivery'],'pdf_attachment')
        self.assertEqual(self.client.put(route,headers=self.headers,json={**details,'auto_report_email':False}).json()['email_delivery'],'disabled')
        self.assertEqual(self.client.put(route,headers=self.headers,json=details).json()['email_delivery'],'disabled')
        no_permission=self.client.put(route,headers=self.headers,json={**details,'adult_permission':False})
        self.assertEqual(no_permission.status_code,422)

    def test_cognitive_transport_falls_back_when_attachment_eligibility_changes(self):
        sid=self.finish_cognitive(pdf_email_authorized=True)
        with patch.dict('os.environ',{'ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS':'false'}), patch.object(cognitive_mail,'send_email') as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next())
            self.assertFalse(cognitive_mail.deliver_cognitive_next())
            send.assert_called_once()
            msg=send.call_args.args[0]
            self.assertEqual(list(msg.iter_attachments()),[])
            text=msg.get_body(('plain',)).get_content()
            self.assertIn(f'View Report: https://example.invalid/?cognitive-report={sid}&attempt=test-{sid}',text)
            self.assertNotIn('download=pdf',text)
        with closing(auth.db()) as c:
            self.assertEqual(tuple(c.execute("SELECT email_status,email_delivery FROM report_jobs").fetchone()),('sent','secure_link'))

    def test_multimodal_message_has_one_protected_link_and_optional_pdf(self):
        from html import unescape
        report_id='report-fixture'
        report_href=f'https://example.invalid/?analysis-report={report_id}'
        for pdf in (None,b'%PDF-1.4 synthetic fixture'):
            with self.subTest(attachment=bool(pdf)):
                message=report_jobs.report_email('owner@example.invalid',report_id,pdf)
                self.assertEqual(message['Subject'],'Your AttenDx report is ready')
                self.assertEqual(message['To'],'owner@example.invalid')
                plain=message.get_body(('plain',)).get_content()
                self.assertIn(f'View Report: {report_href}',plain)
                self.assertNotIn('Download PDF',plain)
                self.assertNotIn('download=pdf',plain)
                self.assertEqual(plain.count(report_href),1)
                html=unescape(message.get_body(('html',)).get_content())
                self.assertIn(f'href="{report_href}"',html)
                self.assertEqual(html.count('href="'),1)
                self.assertNotIn("Download PDF",html)
                self.assertNotIn("download=pdf",html)
                attachments=list(message.iter_attachments())
                self.assertEqual(len(attachments),int(pdf is not None))
                if pdf is not None:
                    self.assertEqual(attachments[0].get_content_type(),'application/pdf')
                    self.assertEqual(attachments[0].get_filename(),'AttenDx-report.pdf')
                    self.assertEqual(attachments[0].get_payload(decode=True),pdf)

    def test_secure_notification_waits_for_canonical_pdf(self):
        sid=self.finish_cognitive(age=13)
        with patch("pdf_delivery.saved_cognitive_pdf",side_effect=ValueError("fixture render failed")) as render, patch.object(cognitive_mail,"send_email") as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next())
            render.assert_called_once()
            send.assert_not_called()
        job=self.client.get(f"/api/assessment-sessions/{sid}",headers=self.headers).json()['analysis_job']
        self.assertEqual(job['status'],'completed')
        self.assertEqual(job['email_status'],'pending')

    def test_opt_out_during_pdf_preparation_prevents_send(self):
        sid=self.finish_cognitive(age=13)

        def disable_notification(*unused,**also_unused):
            with closing(auth.db()) as db,db:
                db.execute("UPDATE assessment_sessions SET consent_data_json=json_set(consent_data_json,'$.auto_report_email',json('false')) WHERE session_id=?",(sid,))
            return b"%PDF-fixture\n%%EOF"

        with patch("pdf_delivery.saved_cognitive_pdf",side_effect=disable_notification), patch.object(cognitive_mail,"send_email") as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next())
            send.assert_not_called()

    def seed_completed_multimodal(self, *, with_source=True):
        origin = self.finish_cognitive(auto=False, age=18)
        attempt = "test-" + origin
        session = self.client.post("/api/workspace-analyses", headers=self.headers,
                                   json={"analysis_type":"multimodal"}).json()
        sid = session["session_id"]
        details = {"subject":"self", "age":18, "sex_male":1, "use":"new", "adult_permission":True,
                   "pdf_email_authorized":True}
        configured = self.client.put(f"/api/multimodal/{sid}/details", headers=self.headers, json=details)
        self.assertEqual(configured.json()["email_delivery"], "pdf_attachment")
        participant = session["participant_id"]
        snapshot = {"session_id": sid, "participant_id": participant, "behavior_source_id":"browser-proxy-"+attempt,
                    "assets":{"eeg":{"sha256":"fixture-eeg"},"mri":{"sha256":"fixture-mri"}}}
        if with_source:
            snapshot["cognitive_pdf_reference"] = {
                "kind": "browser_attempt", "source_id": "browser-proxy-"+attempt, "attempt_id": attempt,
            }
        with closing(auth.db()) as conn, conn:
            conn.execute("UPDATE assessment_sessions SET status='completed' WHERE session_id=?", (sid,))
            conn.execute("""INSERT INTO analysis_runs(run_id,owner_user_id,participant_id,session_id,status,started_at)
                VALUES ('fixture-job','owner',?,?,'completed','1')""", (participant,sid))
            conn.execute("""INSERT INTO classification_reports(report_id,run_id,owner_user_id,participant_id,session_id,
                model_version,created_at,report_json) VALUES
                ('fixture-report','fixture-job','owner',?,?,'frozen-fixture','2026-01-01','{}')""", (participant,sid))
            conn.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,
                kind,status,report_id,email_delivery) VALUES
                ('fixture-job',?,'owner','fixture',?,'1','multimodal','completed','fixture-report','pdf_attachment')""",
                (sid,json.dumps(snapshot)))
        from mail_delivery import attachment_source_fingerprint
        grant={"owner":"owner","session":sid,"recipient":"owner@example.invalid",
               "source_fingerprint":attachment_source_fingerprint(snapshot),"evidence_reference":"synthetic authorization",
               "document_delivery_authorized":True,"dataset_channel_authorized":True,"expires_at":2_100_000_000}
        patcher=patch.dict("os.environ",{"ATTENDX_PDF_EMAIL_AUTHORIZATIONS":json.dumps([grant])})
        patcher.start()
        self.addCleanup(patcher.stop)
        return sid

    def test_multimodal_worker_sends_exactly_two_canonical_pdf_downloads(self):
        self.seed_completed_multimodal()
        route = "/api/reports/fixture-report"
        expected = [self.client.get(route+suffix, headers=self.headers)
                    for suffix in ("/pdf", "/cognitive-pdf")]
        self.assertEqual([r.status_code for r in expected], [200, 200])
        with closing(auth.db()) as conn, patch.object(report_jobs, "send_email") as send:
            self.assertTrue(report_jobs.deliver_next(conn))
            self.assertFalse(report_jobs.deliver_next(conn))
            send.assert_called_once()
            message = BytesParser(policy=policy.default).parsebytes(send.call_args.args[0].as_bytes())
            stored = conn.execute("SELECT email_status,email_delivery FROM report_jobs").fetchone()
        self.assertEqual(tuple(stored), ("sent","pdf_attachment"))
        self.assertEqual(message["To"],"owner@example.invalid")
        self.assertEqual(message.get_body(("html",)).get_content().count('href="'), 1)
        attachments = list(message.iter_attachments())
        self.assertEqual([part.get_filename() for part in attachments],
                         ["AttenDx-Multimodal-Assessment.pdf", "AttenDx-Cognitive-Assessment.pdf"])
        self.assertEqual([part.get_content_type() for part in attachments], ["application/pdf"] * 2)
        self.assertEqual([part.get_payload(decode=True) for part in attachments], [r.content for r in expected])

    def test_multimodal_worker_never_sends_incomplete_attachment_set(self):
        sid = self.seed_completed_multimodal(with_source=False)
        with closing(auth.db()) as conn, patch.object(report_jobs, "send_email") as send:
            self.assertTrue(report_jobs.deliver_next(conn))
            send.assert_not_called()
            self.assertEqual(conn.execute("SELECT email_status FROM report_jobs").fetchone()[0],"pending")
            conn.execute("UPDATE report_jobs SET next_email_at=0")
            conn.execute("UPDATE assessment_sessions SET consent_data_json=? WHERE session_id=?",
                         ('{"auto_report_email":false}',sid))
            conn.commit()
            self.assertTrue(report_jobs.deliver_next(conn))
            send.assert_not_called()
            self.assertEqual(conn.execute("SELECT email_status FROM report_jobs").fetchone()[0],"disabled")

    def test_multimodal_worker_drops_attachments_if_eligibility_is_revoked_during_prepare(self):
        sid = self.seed_completed_multimodal()
        prepare = report_jobs.report_mail_attachments

        def changed(*args):
            parts = prepare(*args)
            # Emulate an administrative permission change while the worker
            # was preparing the files; intake cannot be edited after completion.
            with closing(auth.db()) as conn, conn:
                conn.execute("""UPDATE assessment_sessions SET consent_data_json=json_remove(
                    consent_data_json,'$.pdf_email_authorization') WHERE session_id=?""", (sid,))
            return parts

        with (closing(auth.db()) as conn, patch.object(report_jobs, "report_mail_attachments", side_effect=changed),
              patch.object(report_jobs, "send_email") as send):
            self.assertTrue(report_jobs.deliver_next(conn))
            send.assert_called_once()
            message = send.call_args.args[0]
            self.assertEqual(list(message.iter_attachments()), [])
            self.assertEqual(message.get_body(("html",)).get_content().count('href="'), 1)
            self.assertEqual(tuple(conn.execute("SELECT email_status,email_delivery FROM report_jobs").fetchone()),
                             ("sent", "secure_link"))
