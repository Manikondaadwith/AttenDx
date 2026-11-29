import asyncio
from contextlib import closing
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
import auth
from behavioral import BehavioralSession, save_session
import main
import onboarding
import participants
import report_jobs
from test_file_validation import make_edf, make_nifti


async def run_file_check(function, *args):
    return function(*args)


class SessionEvidenceTests(unittest.TestCase):
    def test_session_report_uses_uploaded_measurements_and_keeps_inference_unavailable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(auth, "DB_PATH", root / "test.sqlite"), patch.object(main, "UPLOAD_DIR", root), patch.object(main, "run_in_threadpool", run_file_check), patch.dict("os.environ", {"ATTENDX_UPLOAD_DIR": str(root), "AUTH_TOKEN_SECRET": "fixture-only-signing-secret"}):
                self.exercise_session()

    def exercise_session(self):
        email = "fixture@example.invalid"
        password = "synthetic-test-fixture"
        owner = "fixture-owner"
        with closing(auth.db()) as conn:
            conn.execute("INSERT INTO users (email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,?,?)",
                         (email, "Fixture", "PT-FIXTURE", auth.password_hash(password), 1, owner))
            conn.commit()
        token = auth.signin(auth.Credentials(email=email, password=password))["token"]
        header = "Bearer " + token
        onboarding.finish_setup(onboarding.Setup(name="Fixture"), header)
        participant = participants.create_participant(header)
        setup = participants.create_assessment_session(participants.SessionCreate(participant_id=participant["participant_id"]), header)
        session_id = setup["session_id"]
        self.assertEqual(setup["consent_status"], "pending")
        self.assertFalse(participants.get_analysis_readiness(session_id, header)["descriptive_ready"])
        with self.assertRaises(HTTPException) as blocked:
            participants.create_session_report(session_id, header)
        self.assertEqual(blocked.exception.status_code, 409)

        participants.record_session_consent(session_id, participants.ConsentRecord(age_group="adult", adult_acknowledged=True), header)
        nifti = bytearray(make_nifti())
        struct.pack_into("<8h", nifti, 352, *range(8))
        files = [("mri", "fixture.nii", nifti), ("eeg", "fixture.edf", make_edf())]
        for modality, filename, payload in files:
            with tempfile.SpooledTemporaryFile() as stream:
                stream.write(payload)
                stream.seek(0)
                asset = asyncio.run(main.upload_research_file(modality, session_id, UploadFile(stream, filename=filename), header))
            self.assertEqual(asset["validation_status"], "passed")
            preview = participants.get_recording_preview(session_id, asset["asset_id"], header)
            self.assertEqual(preview["filename"], filename)
            self.assertIn("intensity_preview" if modality == "mri" else "timeline", preview)
            if modality == "mri":
                self.assertIn("slice_stacks", preview["intensity_preview"])
            with self.assertRaises(HTTPException) as wrong_session:
                participants.get_recording_preview("other-session", asset["asset_id"], header)
            self.assertEqual(wrong_session.exception.status_code, 404)

        events = [{"task_name": task, "is_scored": True, "trial_index": index}
                  for task, count in (("flanker", 20), ("card_sort", 16))
                  for index in range(1, count + 1)]
        save_session(BehavioralSession(session_id="fixture-tasks", assessment_session_id=session_id,
            participant_id=participant["participant_id"], task_version=report_jobs.TASK_VERSION,
            status="completed", started_at="2026-11-26T00:00:00Z", completed_at="2026-11-26T00:05:00Z",
            data={"events": events, "task_summaries": {"flanker": {"attendx_flanker_accuracy_overall": 0.8}}}), header)
        readiness = participants.get_analysis_readiness(session_id, header)
        self.assertTrue(readiness["descriptive_ready"])
        self.assertFalse(readiness["model_available"])
        with self.assertRaises(HTTPException) as no_inference:
            participants.run_multimodal_analysis(session_id, header)
        self.assertEqual(no_inference.exception.status_code, 409)
        job = participants.create_session_report(session_id, header)
        self.assertEqual(job["session_id"], session_id)
        self.assertEqual(participants.create_session_report(session_id, header)["job_id"], job["job_id"])
        with closing(auth.db()) as conn:
            self.assertTrue(report_jobs.run_next(conn))
        completed = participants.get_job(job["job_id"], header)
        self.assertEqual(completed["status"], "completed")
        with closing(auth.db()) as conn:
            detailed = participants.session_summary(conn, session_id, owner)
            statements = []
            conn.set_trace_callback(statements.append)
            self.assertEqual(participants.session_summaries(conn, owner), [detailed])
            self.assertEqual(len(statements), 4)
            # The hosted database adapter accepts SELECT as the first SQL token.
            self.assertTrue(all(sql.lstrip().startswith("SELECT ") for sql in statements))
        saved = participants.get_classification_report(completed["report_id"], header)
        self.assertEqual(saved["report"]["inference_status"], "unavailable")
        self.assertNotIn("illustrations", saved["report"])
        self.assertTrue(report_jobs.render_pdf(saved["report"], saved["created_at"], completed["report_id"]).startswith(b"%PDF"))

    def test_analysis_creation_and_standalone_pdf_are_account_scoped(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(auth, "DB_PATH", Path(temporary) / "test.sqlite"), patch.dict("os.environ", {"AUTH_TOKEN_SECRET": "fixture-only-signing-secret"}):
            with closing(auth.db()) as conn, conn:
                for owner in ("owner", "other"):
                    conn.execute("INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,?,?)",
                                 (f"{owner}@example.invalid", owner, f"PT-{owner}", "", 1, owner))
            header = "Bearer " + auth.token_for("owner@example.invalid", "owner", "PT-owner")
            other = "Bearer " + auth.token_for("other@example.invalid", "other", "PT-other")
            cognitive = participants.create_workspace_analysis(participants.AnalysisCreate(analysis_type="cognitive"), header)
            multi = participants.create_workspace_analysis(participants.AnalysisCreate(analysis_type="multimodal"), header)
            identifier = cognitive["session_id"]
            self.assertRegex(identifier, r"^ADX-[A-F0-9]{16}$")
            self.assertNotEqual(identifier, multi["session_id"])
            self.assertEqual(cognitive["consent_status"], "pending")
            self.assertEqual(participants.list_assessment_sessions(other), [])
            with self.assertRaises(HTTPException) as error:
                participants.record_session_consent(identifier, participants.ConsentRecord(age_group="adult", adult_acknowledged=True), other)
            self.assertEqual(error.exception.status_code, 404)
            with self.assertRaises(HTTPException) as error:
                participants.download_cognitive_pdf(identifier, header)
            self.assertEqual(error.exception.status_code, 404)
            participants.record_session_consent(identifier, participants.ConsentRecord(age_group="adult", adult_acknowledged=True), header)
            with self.assertRaises(HTTPException) as error:
                participants.create_session_report(identifier, header)
            self.assertEqual(error.exception.status_code, 409)
            events = [{"task_name": task, "is_scored": True, "trial_index": i}
                      for task, count in (("flanker", 20), ("card_sort", 16)) for i in range(1, count + 1)]
            save_session(BehavioralSession(session_id="cognitive-fixture", assessment_session_id=identifier,
                participant_id=cognitive["participant_id"], task_version=report_jobs.TASK_VERSION,
                status="completed", started_at="2026-11-27T00:00:00Z", completed_at="2026-11-27T00:05:00Z",
                data={"events": events, "task_summaries": {"flanker": {"attendx_flanker_accuracy_overall": 0.85}}}), header)
            self.assertTrue(participants.get_assessment_session(identifier, header)["behavioral"]["report_available"])
            by_id = {session["session_id"]: session for session in participants.list_assessment_sessions(header)}
            self.assertEqual(set(by_id), {identifier, multi["session_id"]})
            for session_id, summary in by_id.items():
                self.assertEqual(summary, participants.get_assessment_session(session_id, header))
            with self.assertRaises(HTTPException) as error:
                participants.download_cognitive_pdf(identifier, other)
            self.assertEqual(error.exception.status_code, 404)
            self.assertTrue(participants.download_cognitive_pdf(identifier, header).body.startswith(b"%PDF"))
