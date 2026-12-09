from contextlib import closing, ExitStack
from pathlib import Path
import base64
import json
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import main
import report_jobs
from register_model3_behavior import register
from test_file_validation import make_edf, make_nifti


class MultimodalTests(unittest.TestCase):
    def setUp(self):
        resources = ExitStack()
        self.addCleanup(resources.close)
        directory = Path(resources.enter_context(tempfile.TemporaryDirectory()))
        resources.enter_context(patch.object(auth, "DB_PATH", directory / "test.sqlite"))
        resources.enter_context(patch.object(main, "UPLOAD_DIR", directory / "uploads"))
        resources.enter_context(patch.dict("os.environ", {"AUTH_TOKEN_SECRET": "fixture-only-signing-secret",
                                                          "ATTENDX_PUBLIC_APP_URL": "https://attendx.example.invalid"}))
        with closing(auth.db()) as db, db:
            for owner in ("owner", "other"):
                db.execute("INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,?,?)",
                           (f"{owner}@example.invalid", owner, f"PT-{owner}", "", 1, owner))
        self.client = resources.enter_context(closing(TestClient(main.app)))
        self.owner = self.headers("owner")
        self.other = self.headers("other")
        self.session_id = self.client.post("/api/workspace-analyses", headers=self.owner,
                                          json={"analysis_type":"multimodal"}).json()["session_id"]
        self.path = f"/api/multimodal/{self.session_id}"

    @staticmethod
    def headers(owner):
        return {"Authorization": "Bearer " + auth.token_for(f"{owner}@example.invalid", owner, f"PT-{owner}")}

    def save_details(self, **changes):
        body = {"subject":"self", "age":21.5, "sex_male":0, "use":"new", "adult_permission":True}
        return self.client.put(self.path+"/details", headers=self.owner, json=body | changes)

    def upload(self, modality, filename, contents):
        return self.client.post(f"/api/uploads/{modality}", headers=self.owner, params={"session_id":self.session_id},
                                files={"file":(filename,contents)})

    def fixture_recordings(self):
        # Structural file headers and mocked scientific file inspection only.
        embedded_set = b"MATLAB 5.0 MAT-file" + b" " * 130
        with patch.object(main, "inspect_bundle", return_value={"sidecar_sha256": {"fixture.sidecar": "simulated"}}):
            eeg = self.upload("eeg", "fixture.set", embedded_set)
            self.assertEqual(eeg.status_code, 200, eeg.text)
            mri = self.upload("mri", "fixture.nii", make_nifti())
            self.assertEqual(mri.status_code, 200, mri.text)
        return eeg.json(), mri.json()

    def test_verified_history_pdf_and_durable_job(self):
        self.assertEqual(self.save_details().status_code, 200)
        eeg, mri = self.fixture_recordings()
        pdf = b"%PDF-1.4\nVerified source test bytes\n%%EOF"
        trials = [{"outcome": "hit", "rt": 0.5}] * 12 + [{"outcome": "correct rejection", "rt": None}] * 28
        manifest = {
            "eeg_asset_id": eeg["asset_id"], "mri_asset_id": mri["asset_id"],
            "mri_site_acquisition": "HBNsiteRU|HCP", "operator_reference": "unit-test",
            "association_reference": "unit-test", "acquisition_reference": "unit-test",
            "same_participant_confirmed": True, "same_visit_confirmed": True, "authorized_use_confirmed": True,
            "assessment_date": "2025-01-01", "saat_reference": "unit-test", "nih_reference": "unit-test",
            "behavior": {"age": 21.5, "NIH7_Flanker": 100, "NIH7_Card": 100,
                         "protocol": "HBN_ACE_SAAT", "rt_representation": "original_HBN_source",
                         "sustained": trials, "impulsive": trials},
        }
        with closing(auth.db()) as conn, conn:
            source = register(conn, self.session_id, manifest, pdf)
        self.assertFalse(self.client.get(self.path, headers=self.owner).json()["can_begin"])
        route = self.path + "/cognitive-report"
        self.assertEqual(self.client.post(route, headers=self.owner, files={"file":("a.pdf", pdf.replace(b"test", b"tampered"))}).status_code, 422)
        unauthorized = self.client.post(self.path+"/cognitive-history/"+source, headers=self.other)
        self.assertEqual(unauthorized.status_code, 404)
        with patch("model3_intake.runtime_blocker", return_value=None):
            imported = self.client.post(route, headers=self.owner, files={"file":("a.pdf", pdf)})
            self.assertTrue(imported.json()["collection"]["can_begin"], imported.text)
            self.assertTrue(self.client.post(self.path+"/cognitive-history/"+source, headers=self.owner).json()["can_begin"])
            begin = f"/api/analysis-sessions/{self.session_id}"
            job = self.client.post(begin, headers=self.owner).json()
            self.assertEqual(self.client.post(begin, headers=self.owner).json()["job_id"], job["job_id"])

        def fail(snapshot, heartbeat, stopped):
            from scientific_worker import ScientificFailure
            self.assertEqual(snapshot["behavior"], {"schema_version":1, **manifest["behavior"]})
            self.assertTrue(heartbeat("preprocessing_mri"))
            raise ScientificFailure("MRI test failure.")

        with closing(auth.db()) as conn, patch("scientific_worker.run_scientific", side_effect=fail):
            self.assertTrue(report_jobs.run_next(conn))
        job_url = "/api/analysis-jobs/" + job["job_id"]
        failure = self.client.get(job_url, headers=self.owner).json()
        self.assertEqual((failure["status"], failure["error"]), ("failed", "MRI test failure."))
        self.assertEqual(len(self.client.get(self.path, headers=self.owner).json()["assets"]), 2)
        with patch("model3_intake.runtime_blocker", return_value=None):
            self.assertEqual(self.client.post(begin, headers=self.owner).json()["job_id"], job["job_id"])

        def resume(snapshot, heartbeat, stopped):
            self.assertTrue(heartbeat("fusion"))
            return {"report_type": "amfn_model3", "inference_status": "completed", "score": 0.7,
                    "session_id": snapshot["session_id"], "model_version": "AMFN-Model-3",
                    "threshold": 0.8233600276082677, "decision": "NoDX"}

        with closing(auth.db()) as conn, patch("scientific_worker.run_scientific", side_effect=resume):
            self.assertTrue(report_jobs.run_next(conn))
            self.assertFalse(report_jobs.run_next(conn))
        completed = self.client.get(job_url, headers=self.owner).json()
        self.assertEqual(completed["status"], "completed")
        report_url = "/api/reports/" + completed["report_id"]
        self.assertEqual(self.client.get(report_url, headers=self.other).status_code, 404)
        self.assertEqual(self.client.get(report_url, headers=self.owner).json()["report"]["score"], 0.7)
        self.assertEqual(self.client.get(report_url+"/pdf", headers=self.other).status_code,404)
        self.assertTrue(self.client.get(report_url+"/pdf", headers=self.owner).content.startswith(b"%PDF-"))

    def test_issuer_signed_original_report_is_selected_automatically(self):
        import os
        import time
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from compatible_pdf import HISTORICAL_ISSUER, HISTORICAL_MODE, bundle_binding, encode, sign_pdf
        from model3_intake import recording_assets
        from report_pdf import render_pdf

        self.assertEqual(self.save_details(age=21).status_code, 200)
        self.fixture_recordings()
        with closing(auth.db()) as conn:
            session = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=?", (self.session_id,)).fetchone()
            assets = recording_assets(conn, session)
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        trials = [{"outcome": "hit", "rt": 510}] * 12 + [{"outcome": "correct rejection", "rt": None}] * 28
        claims = {"issuer": HISTORICAL_ISSUER, "audience": "fixture-audience", "owner_user_id": "owner",
                  "sex_male": 0, "recordings": bundle_binding(assets), "visit_verified": False, "source_mode": HISTORICAL_MODE, "same_participant_verified": True,
                  "nih_score_kind": "hbn_release_nih7_age_adjusted",
                  "research_use_authorized": True, "assessment_date": None,
                  "expires_at": int(time.time())+600, "mri_site_acquisition": "HBNsiteRU|HCP",
                  "saat_reference": "fixture-SAAT", "nih_reference": "fixture-NIH", "association_reference": "fixture visit",
                  "behavior": {"protocol": "HBN_ACE_SAAT", "rt_representation": "original_HBN_source", "age":21.5,
                               "NIH7_Card": 102, "NIH7_Flanker": 110, "impulsive": trials, "sustained": trials}}
        raw_pdf = render_pdf({"report_type": "verified_behavior_source", "session_id": self.session_id,
                              "NIH7_Card": 102, "NIH7_Flanker": 110}, "2025-01-01", "fixture")
        pdf = sign_pdf(raw_pdf, claims, key)
        route = self.path + "/cognitive-report"
        with patch.dict(os.environ, {"ATTENDX_MODEL3_AUDIENCE": "fixture-audience",
                                    "ATTENDX_MODEL3_ISSUER_KEYS": json.dumps({HISTORICAL_ISSUER: encode(public).decode()})}):
            for bad in (sign_pdf(raw_pdf, dict(claims, owner_user_id="other"), key),
                        sign_pdf(raw_pdf, dict(claims, recordings={}), key),
                        sign_pdf(raw_pdf, dict(claims, nih_score_kind="browser_flanker_accuracy"), key),
                        pdf.replace(b"%PDF-1.4", b"%PDF-1.5", 1)):
                self.assertEqual(self.client.post(route, headers=self.owner, files={"file":("report.pdf",bad)}).status_code,422)
            actual = self.client.post(route, headers=self.owner, files={"file":("report.pdf",pdf)})
            self.assertEqual(actual.status_code,200,actual.text)
            initial_collection = actual.json()["collection"]
            selected_id = initial_collection["selected_cognitive_source_id"]
            self.assertFalse(initial_collection["history"])
            export = self.path+"/cognitive-history/"+selected_id+"/pdf"
            presentation = self.client.get(export, headers=self.owner)
            self.assertEqual(presentation.status_code, 200, presentation.text)
            self.assertNotEqual(presentation.content, pdf)
            self.assertNotIn(b"%ATTENDX-MODEL3-V1 ", presentation.content)
            canonical = presentation.content
            with closing(auth.db()) as conn:
                original, stored = conn.execute(
                    "SELECT issued_pdf,presentation_pdf_v3 FROM amfn_behavior_sources WHERE source_id=?", (selected_id,)
                ).fetchone()
                self.assertEqual(original, pdf)
                self.assertEqual(stored, canonical)
            self.assertEqual(self.client.get(export, headers=self.other).status_code,404)
            self.assertEqual(self.client.post(self.path+"/cognitive-history/"+selected_id,headers=self.owner).status_code,200)
            from model3_intake import scientific_inputs
            with closing(auth.db()) as conn, conn, patch("model3_intake.runtime_blocker", return_value=None):
                saved = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=?", (self.session_id,)).fetchone()
                snapshot = scientific_inputs(conn, saved)[3]
                self.assertEqual(conn.execute("SELECT age FROM multimodal_intake WHERE session_id=?", (self.session_id,)).fetchone()[0], 21)
                self.assertEqual(snapshot["age"], 21.5)
                self.assertEqual(snapshot["behavior_evidence"]["entered_age_years"], 21)
                self.assertFalse(snapshot["behavior_evidence"]["acquisition_age_verified"])
            with patch("model3_intake.runtime_blocker", return_value=None), patch("scientific_worker.run_scientific", return_value={"report_type":"amfn_model3","decision":"NoDX"}):
                job = self.client.post(f"/api/analysis-sessions/{self.session_id}", headers=self.owner)
                self.assertEqual(job.status_code, 202)
                with closing(auth.db()) as conn:
                    self.assertTrue(report_jobs.run_next(conn))
            report = self.client.get("/api/analysis-jobs/" + job.json()["job_id"], headers=self.owner).json()
            document = "/api/reports/" + report["report_id"] + "/cognitive-pdf"
            self.assertEqual(self.client.get(document, headers=self.owner).content, canonical)
            self.assertEqual(self.client.get(document, headers=self.other).status_code, 404)
            self.assertTrue(self.client.get(document.rsplit("/", 1)[0], headers=self.owner).json()["cognitive_pdf_available"])
            # Another adult-self analysis uses a different generated participant ID.
            # The signed source is offered only after revalidating matching recordings.
            original_session, original_path = self.session_id, self.path
            try:
                self.session_id = self.client.post("/api/workspace-analyses", headers=self.owner,
                    json={"analysis_type": "multimodal"}).json()["session_id"]
                self.path = f"/api/multimodal/{self.session_id}"
                self.assertEqual(self.save_details(age=21).status_code, 200)
                self.fixture_recordings()
                resumed = self.client.get(self.path, headers=self.owner).json()
                candidate = next(row for row in resumed["history"] if row["source_id"] == selected_id)
                self.assertEqual(candidate["origin_report_ids"], [report["report_id"]])
                self.assertEqual(candidate["source_category"], "verified_import")
                self.assertIsNone(resumed["selected_cognitive_source_id"])
                self.assertEqual(self.client.get(self.path + "/cognitive-history/" + selected_id + "/pdf", headers=self.owner).content, canonical)
                self.assertIsNone(self.client.get(self.path, headers=self.owner).json()["selected_cognitive_source_id"])
                for tampered in (canonical.replace(b"%PDF-1.4", b"%PDF-1.5", 1),
                                 canonical[:-5] + b"modified\n%%EOF"):
                    self.assertNotEqual(tampered, canonical)
                    self.assertEqual(self.client.post(self.path+"/cognitive-report", headers=self.owner,
                                                      files={"file":("report.pdf",tampered)}).status_code,422)
                approved = self.client.post(self.path+"/cognitive-report", headers=self.owner,
                    files={"file":("report.pdf", canonical)})
                self.assertEqual(approved.status_code, 200, approved.text)
                self.assertEqual(approved.json()["collection"]["selected_cognitive_source_id"], selected_id)
                # Expired presentation remains downloadable by the owner of
                # the archived report, but the reuse download MUST not re-import.
                with patch("compatible_pdf.time.time", return_value=claims["expires_at"]+1):
                    self.assertEqual(self.client.post(self.path+"/cognitive-report", headers=self.owner,
                        files={"file":("report.pdf", canonical)}).status_code, 422)
                with closing(auth.db()) as conn, conn:
                    conn.execute("UPDATE multimodal_intake SET subject='other' WHERE session_id=?", (self.session_id,))
                self.assertEqual(self.client.get(self.path, headers=self.owner).json()["history"], [])
            finally:
                self.session_id, self.path = original_session, original_path
            # A different owner has a real editable draft with the same
            # uploaded fixture bytes and demographics; exact issued bytes
            # alone cannot carry the document across owners.
            owner_headers = self.owner
            try:
                self.owner = self.other
                self.session_id = self.client.post("/api/workspace-analyses", headers=self.owner,
                    json={"analysis_type": "multimodal"}).json()["session_id"]
                self.path = f"/api/multimodal/{self.session_id}"
                self.assertEqual(self.save_details(age=21).status_code, 200)
                self.fixture_recordings()
                self.assertEqual(self.client.post(self.path+"/cognitive-report", headers=self.owner,
                    files={"file":("report.pdf", canonical)}).status_code, 422)
            finally:
                self.owner = owner_headers
                self.session_id, self.path = original_session, original_path
            with patch("compatible_pdf.time.time", return_value=claims["expires_at"]+1):
                self.assertEqual(self.client.get(document, headers=self.owner).content, canonical)
                self.assertEqual(self.client.get(export, headers=self.owner).content, canonical)
                self.assertEqual(self.client.get(export, headers=self.other).status_code, 404)
                from compatible_pdf import reusable_sources
                from multimodal import intake
                with closing(auth.db()) as conn:
                    self.assertEqual(reusable_sources(conn, saved, assets, intake(conn, self.session_id)), [])
                with patch.dict("os.environ", {"ATTENDX_MODEL3_ISSUER_KEYS":"{}"}):
                    self.assertEqual(self.client.get(export, headers=self.owner).status_code, 404)
                    self.assertEqual(self.client.get(document, headers=self.owner).status_code, 404)
        self.assertFalse(self.client.get(self.path,headers=self.owner).json()["cognition_compatible"])

    def test_historical_minor_repeat_on_fresh_alias_with_exact_signed_bundle(self):
        import os
        import time
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from compatible_pdf import HISTORICAL_ISSUER, HISTORICAL_MODE, bundle_binding, encode, sign_pdf
        from model3_intake import recording_assets
        from report_pdf import render_pdf

        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        now = int(time.time())
        raw = render_pdf({"report_type":"verified_behavior_source", "session_id":"synthetic", "NIH7_Card":80, "NIH7_Flanker":85},
                         "2026-01-01", "synthetic")
        trials = [{"outcome": "hit", "rt": 512}] * 12 + [{"outcome": "correct rejection", "rt": None}] * 28

        def draft(age, family):
            self.session_id = self.client.post("/api/workspace-analyses", headers=self.owner,
                json={"analysis_type":"multimodal"}).json()["session_id"]
            self.path = f"/api/multimodal/{self.session_id}"
            self.assertEqual(self.save_details(subject="other",use="existing",age=age,sex_male=1,
                guardian_permission=True,assent=True,authorized_use=True,auto_report_email=False).status_code, 200)
            self.fixture_recordings()
            with closing(auth.db()) as conn, conn:
                # Distinct isolated bundles. No participant data or model execution.
                for modality in ("eeg", "mri"):
                    conn.execute("UPDATE uploaded_assets SET validation_details_json=? WHERE session_id=? AND modality=?",
                        (json.dumps({"primary_sha256": (family+modality)*8,
                                     "sidecar_sha256": {"one":f"{family}-{modality}-sidecar"},
                                     **({"declared_site_acquisition":"HBNsiteRU|HCP"} if modality=="mri" else {})}),
                         self.session_id, modality))
                session = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=?",(self.session_id,)).fetchone()
                return self.session_id, session["participant_id"], bundle_binding(recording_assets(conn, session))

        def make_claims(age, recordings):
            return {"issuer": HISTORICAL_ISSUER,"audience":"fixture-audience","owner_user_id":"owner",
                    "sex_male":1,"recordings":recordings,"visit_verified":False,"source_mode":HISTORICAL_MODE,
                    "same_participant_verified":True,"nih_score_kind":"hbn_release_nih7_age_adjusted",
                    "research_use_authorized":True,"assessment_date":None,"expires_at":now+600,
                    "mri_site_acquisition":"HBNsiteRU|HCP","saat_reference":"synthetic-S",
                    "nih_reference":"synthetic-N","association_reference":"synthetic-I",
                    "behavior":{"protocol":"HBN_ACE_SAAT","rt_representation":"original_HBN_source","age":age,
                                "NIH7_Card":80,"NIH7_Flanker":85,"impulsive":trials,"sustained":trials}}

        def upload(pdf):
            return self.client.post(self.path+"/cognitive-pdf-import",headers=self.owner,
                json={"pdf_base64":base64.b64encode(pdf).decode()})

        with patch.dict(os.environ, {"ATTENDX_MODEL3_AUDIENCE":"fixture-audience",
                                     "ATTENDX_MODEL3_ISSUER_KEYS":json.dumps({HISTORICAL_ISSUER:encode(public).decode()})}):
            origin_a, alias_a, recordings_a = draft(13, "a")
            claims_a = make_claims(13.62, recordings_a)
            pdf_a = sign_pdf(raw, claims_a, key)
            response = upload(pdf_a)
            self.assertEqual(response.status_code, 200, response.text)
            source_a = response.json()["collection"]["selected_cognitive_source_id"]
            self.assertEqual(self.client.post(self.path+"/abandon",headers=self.owner).status_code,204)
            with closing(auth.db()) as conn:
                original = conn.execute("SELECT status,consent_status FROM assessment_sessions WHERE session_id=?", (origin_a,)).fetchone()
                self.assertEqual(tuple(original), ("cancelled","acknowledged"))

            origin_b, alias_b, recordings_b = draft(11, "b")
            pdf_b = sign_pdf(raw, make_claims(11.7, recordings_b), key)
            self.assertEqual(upload(pdf_a).status_code, 422)
            response = upload(pdf_b)
            self.assertEqual(response.status_code, 200, response.text)
            source_b = response.json()["collection"]["selected_cognitive_source_id"]
            self.assertNotEqual(source_a, source_b)
            self.assertEqual(self.client.post(self.path+"/abandon",headers=self.owner).status_code,204)
            _, repeated_b, _ = draft(11, "b")
            self.assertNotEqual(alias_b, repeated_b)
            response = upload(pdf_b)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["collection"]["selected_cognitive_source_id"], source_b)

            session_a, repeated_a, _ = draft(13, "a")
            self.assertNotEqual(alias_a, repeated_a)
            self.assertEqual(upload(pdf_b).status_code, 422)
            self.assertEqual(upload(sign_pdf(raw, dict(claims_a, owner_user_id="other"), key)).status_code,422)
            self.assertEqual(upload(sign_pdf(raw, dict(claims_a, expires_at=now-1), key)).status_code,422)
            self.assertEqual(upload(sign_pdf(raw, dict(claims_a, same_participant_verified=False), key)).status_code,422)
            with patch.dict(os.environ, {"ATTENDX_MODEL3_ISSUER_KEYS":"{}"}):
                self.assertEqual(upload(pdf_a).status_code,422)
            response = upload(pdf_a)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["collection"]["selected_cognitive_source_id"], source_a)
            with patch("model3_intake.runtime_blocker", return_value=None), patch("scientific_worker.run_scientific", return_value={"report_type":"amfn_model3","decision":"NoDX"}):
                route = f"/api/analysis-sessions/{session_a}?expected_source={source_a}"
                one = self.client.post(route,headers=self.owner)
                two = self.client.post(route,headers=self.owner)
                self.assertEqual(one.status_code,202,one.text)
                self.assertEqual(one.json()["job_id"],two.json()["job_id"])
                with closing(auth.db()) as conn:
                    self.assertTrue(report_jobs.run_next(conn))
                    self.assertFalse(report_jobs.run_next(conn))
            job = self.client.get("/api/analysis-jobs/"+one.json()["job_id"], headers=self.owner).json()
            document = f'/api/reports/{job["report_id"]}/cognitive-pdf'
            presentation = self.client.get(document, headers=self.owner)
            self.assertEqual(presentation.status_code, 200, presentation.text)
            self.assertNotEqual(presentation.content, pdf_a)
            canonical_a = presentation.content
            self.assertEqual(self.client.get(document, headers=self.other).status_code, 404)
            replay, _, _ = draft(13, "a")
            self.assertEqual(upload(canonical_a).status_code, 200)
            self.assertIn(source_a, [row["source_id"] for row in self.client.get(self.path,headers=self.owner).json()["history"]])
            self.assertEqual(self.client.post(self.path+"/cognitive-history/"+source_a,headers=self.owner).status_code,200)
            # Abandon is not a consent revocation. A recorded decline is.
            with closing(auth.db()) as conn, conn:
                conn.execute("UPDATE assessment_sessions SET consent_status='declined' WHERE session_id=?", (origin_a,))
            draft(13, "a")
            self.assertEqual(upload(pdf_a).status_code,422)
            self.assertEqual(upload(canonical_a).status_code,422)
            self.assertEqual(self.client.get(self.path,headers=self.owner).json()["history"],[])
            draft(11, "b-modified")
            self.assertEqual(upload(pdf_b).status_code,422)

    def test_unverified_original_source_never_becomes_eligible(self):
        self.assertEqual(self.save_details().status_code, 200)
        eeg, mri = self.fixture_recordings()
        self.assertEqual(self.client.post(self.path + "/original-source", headers=self.owner, json={}).status_code, 404)
        trials = [{"outcome": "hit", "rt": 510}] * 12 + [{"outcome": "correct rejection", "rt": None}] * 28
        manifest = {
            "eeg_asset_id": eeg["asset_id"], "mri_asset_id": mri["asset_id"],
            "mri_site_acquisition": "HBNsiteRU|HCP", "operator_reference": "Authenticated owner attestation",
            "association_reference": "fixture", "acquisition_reference": "fixture",
            "same_participant_confirmed": True, "same_visit_confirmed": True, "authorized_use_confirmed": True,
            "assessment_date": "2025-01-01", "saat_reference": "fixture", "nih_reference": "fixture",
            "behavior": {"age": 21.5, "NIH7_Flanker": 100, "NIH7_Card": 100, "protocol": "HBN_ACE_SAAT",
                         "rt_representation": "original_HBN_source", "sustained": trials, "impulsive": trials},
        }
        with closing(auth.db()) as conn, conn:
            source = register(conn, self.session_id, manifest)
        self.assertEqual(self.client.post(self.path + "/cognitive-history/" + source, headers=self.owner).status_code, 404)
        self.assertFalse(self.client.get(self.path, headers=self.owner).json()["cognition_compatible"])
        with closing(auth.db()) as conn, conn:
            legacy = json.dumps({"behavior_evidence":{"operator_reference":"Authenticated owner attestation"}})
            conn.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,kind)
                VALUES ('legacy-job',?,'owner','legacy',?,'1','multimodal')""", (self.session_id, legacy))
        with closing(auth.db()) as conn, patch("scientific_worker.run_scientific") as run:
            self.assertTrue(report_jobs.run_next(conn))
            run.assert_not_called()
            self.assertEqual(conn.execute("SELECT status FROM report_jobs WHERE job_id='legacy-job'").fetchone()[0], "failed")

    def test_explicit_delivery_opt_out_survives_details_save(self):
        with patch.dict("os.environ", {"ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS": "true"}):
            self.assertEqual(self.save_details().json()["email_delivery"], "secure_link")
            self.assertEqual(self.save_details(pdf_email_authorized=True).json()["email_delivery"], "pdf_attachment")
            response = self.client.put(self.path+"/delivery", headers=self.owner, json={"mode":"disabled"})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.save_details().json()["email_delivery"], "disabled")

    def test_visual_artifacts_are_account_scoped(self):
        import os
        self.assertEqual(self.save_details().status_code,200)
        _, mri = self.fixture_recordings()
        folder="report-"+"a"*32
        root=main.UPLOAD_DIR
        with closing(auth.db()) as conn, conn:
            source=conn.execute("SELECT * FROM uploaded_assets WHERE asset_id=?",(mri["asset_id"],)).fetchone()
            path=(root/source["storage_path"]).parent/folder
            path.mkdir()
            (path/"original.bin").write_bytes(bytes(range(64)))
            (path/"gray.bin").write_bytes(bytes(range(64)))
            (path/"tissue.bin").write_bytes(bytes([1, 2, 3, 0] * 16))
            (path/"influence.json").write_text(json.dumps([[0, 1, 2, .02], [3, 2, 1, -.03]]))
            eeg = {"bands":{"delta":[1,4],"theta":[4,8]}, "frequencies":[1,2,3,4],
                   "sensors":[{"id":"E1","status":"accepted","x":.5,"y":.4},
                              {"id":"E2","status":"accepted","x":.6,"y":.4},
                              {"id":"E3","status":"excluded","x":.7,"y":.4}],
                   "conditions":{
                       "EC":{"E1":{"relative":{"delta":.22,"theta":.12},"power":{"delta":2.8},"psd":[1,2,3,4]},
                             "E2":{"relative":{"delta":.42,"theta":None},"power":{"delta":4.1}},
                             "E3":{"relative":{"delta":.99},"power":{"delta":40}}},
                       "EO":{"E1":{"relative":{"delta":None},"power":{"delta":0}}}}}
            (path/"eeg.json").write_text(json.dumps(eeg))
            spec = {"shape":[4,4,4], "spacing":[1,1,1], "axis_codes":["R","A","S"],
                    "affine":[[1,0,0,-2],[0,1,0,-2],[0,0,1,-2],[0,0,0,1]], "space":"MRI fixture"}
            report={"report_type":"amfn_model3", "session_id":self.session_id, "decision":"NoDX",
                    "score":.4,"threshold":.82,"_visuals":{"asset_id":mri["asset_id"],"folder":folder},
                    "visualizations":{"mri":{"original":spec, "gray":dict(spec, influence=True), "tissue":spec}}}
            conn.execute("""INSERT INTO analysis_runs
                (run_id,owner_user_id,participant_id,session_id,status,started_at)
                VALUES('visual-run','owner',?,?,'completed','1')""",(source["participant_id"],self.session_id))
            conn.execute("""INSERT INTO classification_reports
                (report_id,run_id,owner_user_id,participant_id,session_id,model_version,created_at,report_json)
                VALUES('visual-report','visual-run','owner',?,?,'AMFN-Model-3','1',?)""",
                (source["participant_id"],self.session_id,json.dumps(report)))
        with patch.dict(os.environ, {"ATTENDX_UPLOAD_DIR":str(root)}):
            route="/api/reports/visual-report"
            image=self.client.get(route+"/visuals?kind=mri&plane=axial&index=2",headers=self.owner)
            self.assertTrue(image.json()["image"].startswith("iVBOR"),image.text)
            self.assertEqual(self.client.get(route+"/visuals?kind=mri&index=99",headers=self.owner).status_code,404)
            self.assertEqual(self.client.get(route+"/visuals?kind=mri&index=2",headers=self.other).status_code,404)
            self.assertNotIn("_visuals",self.client.get(route,headers=self.owner).json()["report"])
            summary_url = route + "/visuals?kind=mri-summary"
            summary = self.client.get(summary_url, headers=self.owner).json()
            self.assertEqual(summary["representative"], [3, 2, 1])
            self.assertEqual(summary["features"][0], {"world":[1, 0, -1], "voxel":[3, 2, 1], "effect":-.03})
            self.assertEqual(self.client.get(summary_url, headers=self.other).status_code, 404)
            gray = self.client.get(route + "/visuals?kind=mri&mode=gray&plane=sagittal&index=3",
                                   headers=self.owner).json()
            self.assertEqual(gray["directions"], ["P", "A", "S", "I"])
            self.assertEqual(gray["effects"], summary["features"][:1])
            self.assertTrue(gray["overlay"].startswith("iVBOR"))
            tissue_url = route + "/visuals?kind=mri&mode=tissue&plane=sagittal&index=1"
            full = self.client.get(tissue_url, headers=self.owner).json()
            single = self.client.get(tissue_url + "&tissue=2", headers=self.owner).json()
            self.assertNotEqual(full["image"], single["image"])
            self.assertIsNone(single["overlay"])
            self.assertEqual(self.client.get(tissue_url, headers=self.other).status_code, 404)
            pdf = self.client.get(route + "/pdf", headers=self.owner)
            self.assertEqual(pdf.status_code, 200, pdf.text if pdf.status_code != 200 else "")
            self.assertTrue(pdf.content.startswith(b"%PDF"))
            self.assertEqual(self.client.get(route + "/pdf", headers=self.other).status_code, 404)
            eeg_url=route+"/visuals?kind=eeg"
            body=self.client.get(eeg_url,headers=self.owner).json()
            self.assertEqual(body["totalPowerHz"],[1,30])
            self.assertEqual(body["bands"]["delta"],[1,4])
            self.assertNotIn("EO",body["conditions"])
            self.assertAlmostEqual(body["summary"]["EC"]["delta"]["relative"],.32)
            self.assertEqual(body["summary"]["EC"]["theta"]["electrodes"],1)
            self.assertNotIn("E3",body["conditions"]["EC"])
            self.assertEqual(body["conditions"]["EC"]["E1"]["absolute"]["delta"],2.8)
            self.assertNotIn("psd",body["conditions"]["EC"]["E1"])
            self.assertNotIn("frequencies",body)
            self.assertEqual(self.client.get(eeg_url,headers=self.other).status_code,404)
            spectrum=self.client.get(route+"/visuals?kind=spectrum&condition=EC&electrode=E1",headers=self.owner).json()
            self.assertEqual(spectrum["psd"],[1,2,3,4])

    def test_descriptive_pdf_round_trip_does_not_enable_model(self):
        self.assertEqual(self.save_details().status_code, 200)
        self.fixture_recordings()
        events = [{"task_name": task, "trial_index": index, "is_scored": True}
                  for task, count in (("flanker",20),("card_sort",16)) for index in range(1,count+1)]
        with closing(auth.db()) as conn, conn:
            participant = conn.execute("SELECT participant_id FROM assessment_sessions WHERE session_id=?", (self.session_id,)).fetchone()[0]
            conn.execute("""INSERT INTO behavioral_sessions(session_id,participant_id,task_version,status,started_at,
                completed_at,payload_json,created_at,updated_at,owner_user_id,assessment_session_id)
                VALUES('pdf-test',?,?,'completed','2025-01-01','2025-01-01',?,0,0,'owner',?)""",
                (participant,report_jobs.TASK_VERSION,json.dumps({"events":events}),self.session_id))
        download = self.client.get(f"/api/assessment-sessions/{self.session_id}/cognitive-pdf", headers=self.owner)
        self.assertEqual(download.status_code,200)
        actual = self.client.post(self.path+"/cognitive-report",headers=self.owner,files={"file":("test.pdf",download.content)})
        self.assertEqual(actual.status_code,200,actual.text)
        self.assertFalse(actual.json()["compatible"])
        self.assertEqual(self.client.post(self.path+"/cognitive-report",headers=self.other,files={"file":("test.pdf",download.content)}).status_code,404)
        self.assertFalse(self.client.get(self.path,headers=self.owner).json()["cognition_compatible"])

    def test_browser_cognition_pdf_history_and_new_tasks_share_worker_inputs(self):
        from cognitive_reuse import pdf_attempt
        from model3_intake import scientific_inputs

        def finish(session):
            blocks = [(condition, targets) for condition, targets in
                      (("sustained_attention", 28), ("inhibitory_control", 12))]
            events = [dict(task_name="saat", trial_index=i, condition=condition,
                           stimulus_position="upper" if i <= targets else "lower",
                           outcome="hit" if i <= targets else "correct_rejection",
                           reaction_time_ms=460 + i if i <= targets else None,
                           is_scored=True, trial_valid=True)
                      for condition, targets in blocks for i in range(1, 41)]
            events += [dict(task_name=task, trial_index=i, condition="incongruent",
                            expected_response="left", response="left", is_correct=True, reaction_time_ms=690 + i,
                            is_scored=True, trial_valid=True)
                       for task, count in (("flanker", 20), ("card_sort", 30)) for i in range(1, count + 1)]
            checkpoint = self.client.post("/api/focus-checkpoints", headers=self.owner, json={
                "assessment_id": session["session_id"], "protocol_version": report_jobs.RESEARCH_FOCUS_VERSION,
            })
            self.assertEqual(checkpoint.status_code, 200, checkpoint.text)
            attempt = checkpoint.json()["attempt_id"]
            path = f"/api/focus-checkpoints/{attempt}"
            claimed = self.client.post(path + "/claim", headers=self.owner, json={"revision": 0}).json()
            revision = claimed["revision"]
            for end in (80, 100, 130):
                saved = self.client.put(path, headers=self.owner, json={"revision": revision, "events": events[:end],
                                         "elapsed_ms": 1234, "interrupted": end > 80})
                self.assertEqual(saved.status_code, 200, saved.text)
            record = dict(session_id=attempt, assessment_session_id=session["session_id"],
                          participant_id=session["participant_id"], task_version=report_jobs.RESEARCH_FOCUS_VERSION,
                          status="completed", started_at="2026-11-27T10:00:00Z", completed_at="2026-11-27T10:05:00Z",
                          data={"events": events}, checkpoint_revision=revision)
            for _ in range(2):
                result = self.client.post("/api/behavioral-sessions", headers=self.owner, json=record)
                self.assertEqual(result.status_code, 200, result.text)
            with closing(auth.db()) as conn:
                pdf = conn.execute("SELECT cognitive_pdf FROM behavioral_sessions WHERE session_id=?", (attempt,)).fetchone()[0]
            self.assertEqual(pdf_attempt(pdf), attempt)
            return "browser-proxy-" + attempt, pdf

        def snapshot():
            with closing(auth.db()) as conn:
                target = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=?", (self.session_id,)).fetchone()
                blockers, _, _, inputs = scientific_inputs(conn, target)
            self.assertFalse(blockers)
            return inputs

        with patch("model3_intake.browser_proxies_enabled", return_value=True), patch("model3_intake.runtime_blocker", return_value=None):
            self.assertEqual(self.save_details().status_code, 200)
            self.fixture_recordings()
            target = self.client.get("/api/assessment-sessions/" + self.session_id, headers=self.owner).json()
            fresh_id, fresh_pdf = finish(target)
            fresh = snapshot()
            self.assertEqual(fresh["behavior_source_id"], fresh_id)
            self.assertEqual(self.client.post(self.path + "/cognitive-history/" + fresh_id, headers=self.owner).status_code, 200)
            self.assertEqual(snapshot(), fresh)
            route = self.path + "/cognitive-pdf-import"
            encode = lambda pdf: {"pdf_base64": base64.b64encode(pdf).decode()}
            imported = self.client.post(route, headers=self.owner, json=encode(fresh_pdf))
            self.assertEqual(imported.status_code, 200, imported.text)
            self.assertEqual(snapshot(), fresh)

            standalone = self.client.post("/api/workspace-analyses", headers=self.owner, json={
                "analysis_type": "cognitive", "cognitive_acknowledged": True, "cognitive_age": 21.5,
            }).json()
            self.assertNotEqual(standalone["session_id"], self.session_id)
            source, pdf = finish(standalone)
            listing = self.client.get("/api/assessment-sessions", headers=self.owner).json()
            self.assertTrue(next(s for s in listing if s["session_id"] == standalone["session_id"])["behavioral"]["report_available"])
            collection = self.client.get(self.path, headers=self.owner).json()
            self.assertIn(source, [row["source_id"] for row in collection["history"]])
            history = self.path + "/cognitive-history/" + source
            browser_pdf = self.client.get(history + "/pdf", headers=self.owner).content
            standalone_pdf = "/api/assessment-sessions/" + standalone["session_id"] + "/cognitive-pdf"
            self.assertEqual(self.client.get(standalone_pdf, headers=self.owner).content, browser_pdf)
            self.assertEqual(self.client.post(history, headers=self.owner).status_code, 200)
            historical = snapshot()
            self.assertEqual(historical["behavior"], fresh["behavior"])
            self.assertEqual(self.client.post(route, headers=self.owner, json=encode(pdf)).status_code, 200)
            self.assertEqual(self.client.post(route, headers=self.owner, json=encode(browser_pdf)).status_code, 200)
            self.assertEqual(snapshot(), historical)
            self.assertEqual(self.client.post(route, headers=self.other, json=encode(pdf)).status_code, 404)
            self.assertEqual(self.client.post(route, headers=self.owner, json=encode(pdf.replace(b"%PDF-1", b"%PDF-2", 1))).status_code, 422)
            legacy = self.client.post("/api/workspace-analyses", headers=self.owner, json={
                "analysis_type": "cognitive", "cognitive_acknowledged": True,
            }).json()
            legacy_source, legacy_pdf = finish(legacy)
            confirmation = "confirm-browser-" + legacy_source.removeprefix("browser-proxy-")
            rows = self.client.get(self.path, headers=self.owner).json()["history"]
            self.assertTrue(next(row for row in rows if row["source_id"]==confirmation)["requires_confirmation"])
            verified = self.client.post(route, headers=self.owner, json=encode(legacy_pdf))
            self.assertEqual(verified.json().get("confirmation_source"), confirmation, verified.text)
            self.assertEqual(self.client.post(route, headers=self.other, json=encode(legacy_pdf)).status_code, 404)
            self.assertEqual(self.client.post(route, headers=self.owner, json=encode(legacy_pdf.replace(b"%PDF-1", b"%PDF-2", 1))).status_code, 422)
            self.assertEqual(self.client.post(self.path+"/cognitive-history/"+confirmation,headers=self.other).status_code,404)
            self.assertEqual(self.client.post(self.path+"/cognitive-history/"+confirmation,headers=self.owner).status_code,200)
            self.assertEqual(snapshot()["behavior"], fresh["behavior"])
            self.assertEqual(self.client.post(route, headers=self.owner, json=encode(legacy_pdf)).json().get("compatible"),True)
            with closing(auth.db()) as conn:
                meta=json.loads(conn.execute("SELECT consent_data_json FROM assessment_sessions WHERE session_id=?",(legacy["session_id"],)).fetchone()[0])
            self.assertEqual(meta["consent_version"],"attendx-focus-adult-v1")
            self.assertEqual(meta["legacy_reuse_attested_age"],21.5)
            with closing(auth.db()) as conn, conn:
                conn.execute("UPDATE multimodal_intake SET subject='other' WHERE session_id=?", (self.session_id,))
            self.assertEqual(self.client.post(history, headers=self.owner).status_code, 404)
            denied = self.client.post(route, headers=self.owner, json=encode(pdf))
            self.assertFalse(denied.json().get("compatible", False))
            self.assertEqual(self.client.get(history + "/pdf", headers=self.owner).status_code, 404)
            self.assertEqual(snapshot()["behavior_source_id"], fresh_id)

            # A saved but not yet rendered exact browser attempt stays available
            # for selection; failed rendering never rolls back the scientific job.
            attempt_id = source.removeprefix("browser-proxy-")
            with closing(auth.db()) as conn, conn:
                conn.execute("UPDATE multimodal_intake SET subject='self' WHERE session_id=?", (self.session_id,))
                conn.execute("UPDATE behavioral_sessions SET cognitive_pdf=NULL,presentation_pdf_v3=NULL WHERE session_id=?", (attempt_id,))
            listing = self.client.get("/api/assessment-sessions", headers=self.owner).json()
            entry = next(row for row in listing if row["session_id"] == standalone["session_id"])
            self.assertEqual(entry["behavioral"]["attempt_id"], attempt_id)
            candidate = next(row for row in self.client.get(self.path, headers=self.owner).json()["history"]
                             if row["source_id"] == source)
            self.assertTrue(candidate["pdf_available"])
            confirm = self.client.post(history, headers=self.owner).json()
            self.assertEqual(confirm["selected_cognitive_source_id"], source)

            begin = f"/api/analysis-sessions/{self.session_id}"
            self.assertEqual(self.client.post(begin, params={"expected_source": fresh_id}, headers=self.owner).status_code, 409)
            queued = self.client.post(begin, params={"expected_source": source}, headers=self.owner)
            self.assertEqual(queued.status_code, 202, queued.text)
            repeated = self.client.post(begin, params={"expected_source": source}, headers=self.owner)
            self.assertEqual(repeated.json()["job_id"], queued.json()["job_id"])
            self.assertEqual(self.client.post(begin, params={"expected_source": fresh_id}, headers=self.owner).status_code, 409)
            with (patch("scientific_worker.run_scientific", return_value={"report_type":"amfn_model3","decision":"NoDX"}) as science,
                  patch("report_jobs.render_pdf", side_effect=RuntimeError("fixture rendering outage")),
                  patch("cognitive_reuse.render_cognitive_pdf", side_effect=RuntimeError("fixture rendering outage"))):
                with closing(auth.db()) as conn:
                    self.assertTrue(report_jobs.run_next(conn))
                job = self.client.get("/api/analysis-jobs/" + queued.json()["job_id"], headers=self.owner).json()
                report_url = "/api/reports/" + job["report_id"]
                cognitive_url = report_url + "/cognitive-pdf"
                self.assertEqual(job["status"], "completed")
                details = self.client.get(report_url, headers=self.owner).json()
                self.assertEqual(details["cognitive_pdf_status"], "preparable")
                self.assertEqual(details["combined_pdf_status"], "preparable")
                self.assertEqual(self.client.get(cognitive_url, headers=self.owner).status_code, 503)
                self.assertEqual(self.client.get(cognitive_url, headers=self.other).status_code, 404)
                with patch("participants.render_pdf", side_effect=RuntimeError("fixture rendering outage")):
                    self.assertEqual(self.client.get(report_url + "/pdf", headers=self.owner).status_code, 503)
                science.assert_called_once()

            repaired = b"%PDF-exact-archived-attempt-fixture\n%%EOF"
            with patch("cognitive_reuse.render_cognitive_pdf", return_value=repaired) as cog_render:
                for _ in range(2):
                    retrieved = self.client.get(cognitive_url, headers=self.owner)
                    self.assertEqual(retrieved.status_code, 200, retrieved.text)
                    self.assertEqual(retrieved.content, repaired)
                cog_render.assert_called_once()
                self.assertEqual(cog_render.call_args.args[:2], (standalone["session_id"], attempt_id))
            self.assertEqual(self.client.get(report_url, headers=self.owner).json()["cognitive_pdf_status"], "ready")
            self.assertTrue(self.client.get(report_url + "/pdf", headers=self.owner).content.startswith(b"%PDF"))
            self.assertEqual(self.client.get(report_url, headers=self.owner).json()["combined_pdf_status"], "ready")
            with closing(auth.db()) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM analysis_runs WHERE session_id=?", (self.session_id,)).fetchone()[0], 1)

    def test_unspecified_provenance_preserves_permission_requirements(self):
        self.assertEqual(self.save_details(use="unspecified", adult_permission=False).status_code, 422)
        self.assertEqual(self.save_details(use="unspecified", subject="other").status_code, 422)
        response = self.save_details(use="unspecified")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["details"]["use"], "unspecified")
        self.assertEqual(self.save_details(use="existing").status_code, 422)
        self.assertEqual(self.save_details(use="existing", authorized_use=True).status_code, 200)
        saved = self.client.get(self.path, headers=self.owner)
        self.assertEqual(saved.json()["details"]["use"], "existing")

    def test_permission_and_structural_sequence_are_server_enforced(self):
        self.assertEqual(self.upload("eeg","fixture.edf",make_edf()).status_code,409)
        self.assertEqual(self.client.get(self.path,headers=self.other).status_code,404)
        self.assertEqual(self.client.post(f"/api/analysis-sessions/{self.session_id}",headers=self.other).status_code,404)
        self.assertEqual(self.save_details(subject="other").status_code,422)
        self.assertEqual(self.save_details(age=15,guardian_permission=True,authorized_use=True).status_code,422)
        self.assertEqual(self.save_details(age=15,guardian_permission=True,assent=True,authorized_use=True).status_code,200)
        self.assertEqual(self.upload("mri","fixture.nii",make_nifti()).status_code,409)
        self.assertEqual(self.upload("eeg","bad.edf",b"invalid").status_code,422)
        self.assertEqual(self.upload("eeg","first.edf",make_edf()).status_code,422)
        self.assertEqual(self.upload("eeg","first.set",b"MATLAB 5.0 MAT-file"+b" "*130).status_code,422)
        first, MRI = self.fixture_recordings()
        self.assertEqual(first["validation_status"],"passed")
        self.assertEqual(self.upload("mri","bad.nii",b"invalid").status_code,422)
        saved = self.client.get(self.path,headers=self.owner).json()
        self.assertEqual({asset["asset_id"] for asset in saved["assets"]},{first["asset_id"], MRI["asset_id"]})
        self.assertFalse(saved["can_begin"])
        self.assertEqual(self.save_details(age=19).status_code,409)
        with patch.object(main, "inspect_bundle", return_value={"sidecar_sha256":{"fixture.sidecar":"simulated"}}):
            replaced = self.upload("eeg","replacement.set",b"MATLAB 5.0 MAT-file"+b"e"*130)
        self.assertEqual(replaced.status_code,200,replaced.text)
        new = replaced.json()
        saved = self.client.get(self.path,headers=self.owner).json()
        self.assertEqual(next(asset for asset in saved["assets"] if asset["modality"]=="eeg")["asset_id"],new["asset_id"])
        self.assertFalse(saved["cognition_compatible"])
        self.assertEqual(saved["history"], [])
        self.assertEqual(self.client.post(f"/api/preview-sessions/{self.session_id}",headers=self.owner).status_code,409)
        self.assertEqual(self.client.post(f"/api/analysis-sessions/{self.session_id}",headers=self.owner).status_code,409)
        with closing(auth.db()) as db:
            old = db.execute("SELECT upload_status,processing_status FROM uploaded_assets WHERE asset_id=?",
                             (first["asset_id"],)).fetchone()
            self.assertEqual(tuple(old),("superseded","invalidated"))
        self.assertEqual(self.client.post(self.path+"/abandon",headers=self.other).status_code,404)
        self.assertEqual(self.client.post(self.path+"/abandon",headers=self.owner).status_code,204)
        self.assertEqual(self.upload("eeg","late.edf",make_edf()).status_code,409)
        stopped = self.client.get(self.path,headers=self.owner).json()
        self.assertEqual(stopped["status"],"cancelled")
        self.assertEqual(len(stopped["assets"]),2)

    def test_secure_email_requires_owner_opt_in_and_a_saved_model_report(self):
        self.assertEqual(self.save_details().status_code,200)
        preference = self.client.put(self.path+"/delivery",headers=self.owner,json={"mode":"secure_link"})
        self.assertEqual(preference.json()["email_delivery"],"secure_link")
        report_id = "synthetic-model-report"
        with closing(auth.db()) as db, db:
            participant_id = db.execute("SELECT participant_id FROM assessment_sessions WHERE session_id=?",
                                        (self.session_id,)).fetchone()[0]
            db.execute("""INSERT INTO report_jobs (job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,
                kind,status,report_id,email_delivery) VALUES ('job',?,'owner','fixture','{}','1','multimodal','completed',?,'secure_link')""",
                (self.session_id,report_id))
            db.commit()
            self.assertFalse(report_jobs.deliver_next(db))
            db.execute("INSERT INTO analysis_runs(run_id,owner_user_id,participant_id,session_id,status,started_at) VALUES('run','owner',?,?,'completed','1')",
                       (participant_id,self.session_id))
            db.execute("""INSERT INTO classification_reports(report_id,run_id,owner_user_id,participant_id,session_id,model_version,created_at,report_json)
                       VALUES (?,'run','owner',?,?,'frozen-fixture','1','{}')""",(report_id,participant_id,self.session_id))
        with closing(auth.db()) as db, patch.object(report_jobs,"send_email") as send:
            self.assertTrue(report_jobs.deliver_next(db))
            self.assertFalse(report_jobs.deliver_next(db))
        message = send.call_args.args[0]
        self.assertEqual(message["To"], "owner@example.invalid")
        self.assertEqual(message["Subject"], "Your AttenDx report is ready")
        self.assertIn("/?analysis-report=synthetic-model-report",message.get_body(("plain",)).get_content())
        self.assertFalse(any(part.get_content_type()=="application/pdf" for part in message.walk()))
        for endpoint in (f"/api/reports/{report_id}",f"/api/reports/{report_id}/pdf","/api/analysis-jobs/job"):
            self.assertEqual(self.client.get(endpoint,headers=self.other).status_code,404)
        self.assertEqual(self.client.get("/api/analysis-jobs/job",headers=self.owner).json()["email_status"],"sent")
        with closing(auth.db()) as db, patch.object(report_jobs, "send_email") as send:
            db.execute("UPDATE report_jobs SET email_status='sending',next_email_at=0 WHERE job_id='job'")
            db.commit()
            self.assertFalse(report_jobs.deliver_next(db))
            send.assert_not_called()
        self.assertEqual(self.client.get("/api/analysis-jobs/job",headers=self.owner).json()["email_status"],"delivery_uncertain")

    def test_pdf_delivery_requires_explicit_attachment_preference(self):
        self.assertEqual(self.save_details().status_code, 200)
        with patch.dict("os.environ", {"ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS": "false"}):
            denied = self.client.put(self.path + "/delivery", headers=self.owner, json={"mode": "pdf_attachment"})
        self.assertEqual(denied.status_code, 409)
        with patch.dict("os.environ", {"ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS": "true"}):
            still_denied = self.client.put(self.path + "/delivery", headers=self.owner, json={"mode": "pdf_attachment"})
            self.assertEqual(still_denied.status_code, 409)
            self.assertEqual(self.save_details(pdf_email_authorized=True).status_code, 200)
            accepted = self.client.put(self.path + "/delivery", headers=self.owner, json={"mode": "pdf_attachment"})
            self.assertEqual(accepted.status_code, 200)
            self.assertEqual(accepted.json()["email_delivery"], "pdf_attachment")
            with closing(auth.db()) as db, db:
                participant = db.execute("SELECT participant_id FROM assessment_sessions WHERE session_id=?",
                                         (self.session_id,)).fetchone()[0]
                db.execute("""INSERT INTO analysis_runs(run_id,owner_user_id,participant_id,session_id,status,started_at)
                    VALUES ('pdf-run','owner',?,?,'completed','1')""", (participant, self.session_id))
                db.execute("""INSERT INTO classification_reports(report_id,run_id,owner_user_id,participant_id,session_id,
                    model_version,created_at,report_json) VALUES ('pdf-report','pdf-run','owner',?,?,'frozen-fixture','1','{}')""",
                           (participant, self.session_id))
                inputs={"behavior_source_id":"fixture","assets":{"eeg":{"sha256":"fixture-eeg"},"mri":{"sha256":"fixture-mri"}},
                        "cognitive_pdf_reference":{"kind":"browser_attempt","source_id":"fixture","owner_user_id":"owner",
                            "session_id":self.session_id,"origin_id":self.session_id}}
                db.execute("""INSERT INTO report_jobs(job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,
                    kind,status,report_id,email_delivery) VALUES
                    ('pdf-job',?,'owner','fixture',?,'1','multimodal','completed','pdf-report','pdf_attachment')""",
                           (self.session_id,json.dumps(inputs)))
            pdf = b"%PDF-1.4\nCombined\n%%EOF\n"
            cognitive = b"%PDF-1.4\nCognitive\n%%EOF\n"
            with (closing(auth.db()) as db, patch.object(report_jobs, "render_pdf", return_value=pdf),
                  patch("pdf_delivery.associated_cognitive_document", return_value=("ready", cognitive)),
                  patch.object(report_jobs, "send_email") as send):
                self.assertTrue(report_jobs.deliver_next(db))
                self.assertFalse(report_jobs.deliver_next(db))
            send.assert_called_once()
            message = send.call_args.args[0]
            self.assertEqual(message["To"], "owner@example.invalid")
            combined_part, cognitive_part = list(message.iter_attachments())
            self.assertEqual(combined_part.get_content_type(), "application/pdf")
            self.assertEqual(combined_part.get_payload(decode=True), pdf)
            self.assertEqual(cognitive_part.get_content_type(), "application/pdf")
            self.assertEqual(cognitive_part.get_payload(decode=True), cognitive)
