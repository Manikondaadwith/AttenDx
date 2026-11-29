import os,tempfile,time,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from fastapi import HTTPException
import auth, participants, account_delete, focus_checkpoints

class AccountAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'uploads'
        self.password='StrongFixture9'
        for p in (patch.object(auth,'DB_PATH',Path(self.temp.name)/'db.sqlite'),patch.dict(os.environ,{'AUTH_TOKEN_SECRET':'fixture-signing','ATTENDX_UPLOAD_DIR':str(self.root)})):
            p.start();self.addCleanup(p.stop)
        with closing(auth.db()) as c,c:
            for owner in ('owner','other'):
                c.execute('INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id,email_verified) VALUES (?,?,?,?,1,?,1)',(owner+'@example.invalid',owner,'LEGACY-'+owner,auth.password_hash(self.password),owner))
        self.token=auth.token_for('owner@example.invalid','owner','LEGACY-owner')
        self.header='Bearer '+self.token
        self.other='Bearer '+auth.token_for('other@example.invalid','other','LEGACY-other')
    def assert_status(self,status,fn,*args):
        with self.assertRaises(HTTPException) as e:fn(*args)
        self.assertEqual(e.exception.status_code,status)
    def test_minor_requires_all_three_permission_fields_and_preserves_email_choice(self):
        args=dict(analysis_type='cognitive',cognitive_acknowledged=True,cognitive_age=15,auto_report_email=True)
        for partial in ({},{'guardian_acknowledged':True},{'guardian_acknowledged':True,'child_assent':True}):
            self.assert_status(422,participants.create_workspace_analysis,participants.AnalysisCreate(**args,**partial),self.header)
        result=participants.create_workspace_analysis(participants.AnalysisCreate(**args,guardian_acknowledged=True,child_assent=True,authorized_use=True),self.header)
        self.assertEqual(result['consent_status'],'acknowledged');self.assertEqual(result['consent']['age_group'],'minor');self.assertTrue(result['consent']['auto_report_email']);self.assertFalse(result['consent']['adult_acknowledged'])
        self.assertEqual(result['consent']['cognitive_age'],15)
        disabled = participants.create_workspace_analysis(participants.AnalysisCreate(
            **(args | {"auto_report_email": False}), guardian_acknowledged=True, child_assent=True,
            authorized_use=True), self.header)
        self.assertFalse(disabled["consent"]["auto_report_email"])
        req=focus_checkpoints.StartRequest(assessment_id=result['session_id'],protocol_version='attendx-focus-research-v3',claim_new=True)
        self.assert_status(404,focus_checkpoints.start_checkpoint,req,self.other)
        self.assertTrue(focus_checkpoints.start_checkpoint(req,self.header)['created'])
    def test_adult_unchanged(self):
        result=participants.create_workspace_analysis(participants.AnalysisCreate(analysis_type='cognitive',cognitive_acknowledged=True,cognitive_age=18,auto_report_email=True),self.header)
        self.assertEqual(result['consent']['consent_version'],'attendx-focus-self-v2');self.assertTrue(result['consent']['auto_report_email'])
    def test_delete_password_owner_file_and_token_boundaries(self):
        sessions=[]
        for header,owner in [(self.header,'owner'),(self.other,'other')]:
            s=participants.create_workspace_analysis(participants.AnalysisCreate(analysis_type='multimodal'),header);sessions.append(s)
            relative=Path('eeg')/s['participant_id']/s['session_id']/'bundle'/'fixture.set';target=self.root/relative;target.parent.mkdir(parents=True);target.write_bytes(b'private-'+owner.encode());(target.parent/'metadata.tsv').write_text('fixture')
            with closing(auth.db()) as c,c:
                c.execute("INSERT INTO uploaded_assets(asset_id,owner_user_id,participant_id,session_id,modality,original_filename,stored_filename,storage_path,content_type,size_bytes,uploaded_at,upload_status,validation_status,processing_status) VALUES (?,?,?,?,?,?,?,?,?,1,'2026-11-29','uploaded','passed','pending')",(owner,owner,s['participant_id'],s['session_id'],'eeg','fixture.set','fixture.set',str(relative),'application/octet-stream'))
        self.assert_status(403,account_delete.delete_account,account_delete.DeleteRequest(password='wrong'),self.header)
        with closing(auth.db()) as c,c:
            c.execute("INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,status) VALUES ('fixture',?,'owner','x','{}','2026-11-29','queued')",(sessions[0]['session_id'],))
        self.assert_status(409,account_delete.delete_account,account_delete.DeleteRequest(password=self.password),self.header)
        with closing(auth.db()) as c,c:c.execute("DELETE FROM report_jobs WHERE job_id='fixture'")
        self.assertTrue(account_delete.delete_account(account_delete.DeleteRequest(password=self.password),self.header)['deleted'])
        self.assertFalse((self.root/'eeg'/sessions[0]['participant_id']).exists());self.assertTrue((self.root/'eeg'/sessions[1]['participant_id']).exists())
        self.assertIsNone(auth.user_from_token(self.token))
        with closing(auth.db()) as c,c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM users').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM uploaded_assets').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM assessment_sessions').fetchone()[0],1)
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            c.execute("INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id,email_verified) VALUES ('owner@example.invalid','new','LEGACY-new','',1,'new',1)")
        self.assertIsNone(auth.user_from_token(self.token))
    @unittest.skipUnless(hasattr(auth,'ensure_signup_capacity'),'Cloud account limit only')
    def test_cloud_capacity_is_enforced(self):
        with closing(auth.db()) as c,c:
            for i in range(18):c.execute('INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,1,?)',(f'x{i}@example.invalid','x',f'p{i}','',f'x{i}'))
            self.assert_status(403,auth.ensure_signup_capacity,c)
        self.assert_status(403,auth._issue_code,'new@example.invalid','signup','fixture')
        email='new@example.invalid';verification='a'*40;now=int(time.time())
        with closing(auth.db()) as c,c:c.execute('INSERT INTO auth_email_challenges(purpose,email,challenge_hash,sent_at,code_expires_at,verification_hash,verification_expires_at) VALUES (?,?,?,?,?,?,?)',('signup',email,'fixture',now,now+600,auth._digest('signup',email,'verified',verification),now+600))
        self.assert_status(403,auth.signup,auth.Credentials(email=email,password=self.password,terms_accepted=True,verification_token=verification))
        self.assertEqual(auth._signin(auth.Credentials(email='owner@example.invalid',password=self.password),'fixture')['userId'],'owner')
        with closing(auth.db()) as c,c:c.execute("DELETE FROM users WHERE user_id='x0'")
        self.assertEqual(auth.signup(auth.Credentials(email=email,password=self.password,terms_accepted=True,verification_token=verification))['email'],email)

if __name__=='__main__':unittest.main()
