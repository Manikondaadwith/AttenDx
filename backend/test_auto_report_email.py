from contextlib import closing, ExitStack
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
    def finish_cognitive(self, auto=True, age=18):
        s=self.client.post('/api/workspace-analyses',headers=self.headers,json={'analysis_type':'cognitive','cognitive_acknowledged':True,'cognitive_age':age,'auto_report_email':auto,'guardian_acknowledged':True,'child_assent':True,'authorized_use':True}).json()
        events=[dict(task_name='saat',condition=condition,trial_index=i,is_scored=True,trial_valid=True,stimulus_position='upper' if i<=targets else 'lower') for condition,targets in [('sustained_attention',28),('inhibitory_control',12)] for i in range(1,41)] + [dict(task_name=task,trial_index=i,is_scored=True,trial_valid=True) for task,count in [('flanker',20),('card_sort',16)] for i in range(1,count+1)]
        attempt=dict(session_id='test-'+s['session_id'],assessment_session_id=s['session_id'],participant_id=s['participant_id'],task_version=report_jobs.FOCUS_VERSION,status='completed',started_at='2026-11-27T10:00:00Z',completed_at='2026-11-27T10:04:00Z',data={'events':events,'task_summaries':{'flanker':{'attendx_flanker_accuracy_overall':1}}})
        for _ in range(2):
            r=self.client.post('/api/behavioral-sessions',headers=self.headers,json=attempt);self.assertEqual(r.status_code,200,r.text)
            self.assertIsNone(r.json()["task_summaries"]["flanker"]["attendx_flanker_accuracy_overall"])
        return s['session_id']
    def test_default_mail_same_pdf_single_queue(self):
        sid=self.finish_cognitive()
        with closing(auth.db()) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM report_jobs WHERE kind='cognitive_mail'").fetchone()[0],1)
        pdf=self.client.get('/api/assessment-sessions/'+sid+'/cognitive-pdf',headers=self.headers).content
        with patch.object(cognitive_mail,'send_email') as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next());self.assertFalse(cognitive_mail.deliver_cognitive_next());send.assert_called_once()
            msg=send.call_args.args[0];self.assertEqual(msg['To'],'owner@example.invalid');self.assertEqual(list(msg.iter_attachments())[0].get_payload(decode=True),pdf)
        self.assertEqual(self.client.get('/api/assessment-sessions/'+sid,headers=self.headers).json()['analysis_job']['email_status'],'sent')
    def test_disabled_and_other_participant(self):
        self.finish_cognitive(False)
        with closing(auth.db()) as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM report_jobs').fetchone()[0],0)
        for subject,age,expected in [('self',18,'pdf_attachment'),('other',18,'secure_link'),('self',16,'secure_link'),('other',16,'secure_link')]:
            sid=self.client.post('/api/workspace-analyses',headers=self.headers,json={'analysis_type':'multimodal'}).json()['session_id']
            r=self.client.put('/api/multimodal/'+sid+'/details',headers=self.headers,json={'subject':subject,'age':age,'sex_male':1,'use':'new','adult_permission':True,'guardian_permission':True,'assent':True,'authorized_use':True,'auto_report_email':True})
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['email_delivery'],expected)
    def test_minor_cognitive_secure_link(self):
        self.finish_cognitive(age=13)
        with patch.object(cognitive_mail,'send_email') as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next());self.assertFalse(cognitive_mail.deliver_cognitive_next());send.assert_called_once()
            msg=send.call_args.args[0];self.assertEqual(msg['To'],'owner@example.invalid');self.assertEqual(list(msg.iter_attachments()),[])
            self.assertIn('/?workspace=history',msg.get_body(('plain',)).get_content())
    def test_permission_recheck(self):
        sid=self.finish_cognitive()
        with closing(auth.db()) as c,c:c.execute("UPDATE assessment_sessions SET consent_data_json='{}' WHERE session_id=?",(sid,))
        with patch.object(cognitive_mail,'send_email') as send:
            self.assertTrue(cognitive_mail.deliver_cognitive_next());send.assert_not_called()
        with closing(auth.db()) as c:self.assertEqual(c.execute('SELECT email_status FROM report_jobs').fetchone()[0],'failed')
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
