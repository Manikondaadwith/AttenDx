import asyncio
import json
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

import amoeba
import auth
import main
import multimodal
import participants


class AmoebaTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.addCleanup(patch.stopall)
        patch.object(auth, "DB_PATH", Path(directory.name) / "test.sqlite3").start()
        patch.dict("os.environ", {"AUTH_TOKEN_SECRET": "amoeba-test-signing"}).start()
        patch.object(amoeba, "provider", ("https://api.groq.com/openai/v1/chat/completions", "fixture", "fixture-model")).start()
        patch.object(amoeba, "CONVERSATIONS", {}).start()
        patch.object(amoeba, "REQUESTS", {}).start()
        with closing(auth.db()) as connection, connection:
            for owner in ("owner", "other"):
                connection.execute("INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,?,?)",
                    (f"{owner}@example.invalid", f"Private {owner}", f"PT-{owner}", "", 1, owner))
        self.owner = self.headers("owner")
        self.other = self.headers("other")
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)

    async def asyncTearDown(self):
        for key in list(amoeba.CONVERSATIONS):
            amoeba._discard(key)
        await asyncio.sleep(0)

    @staticmethod
    def headers(owner):
        token = auth.token_for(f"{owner}@example.invalid", owner, f"PT-{owner}")
        return {"Authorization": "Bearer " + token}

    async def test_context_is_owned_and_only_operational_flags_are_forwarded(self):
        analysis = participants.create_workspace_analysis(participants.AnalysisCreate(analysis_type="multimodal"), self.owner["Authorization"])
        identifier = analysis["session_id"]
        response = await self.client.post("/api/amoeba/turn", headers=self.other,
            json={"message": "Why did the upload fail?", "route": "Multimodal analysis", "analysis_id": identifier})
        self.assertEqual(response.status_code, 404)
        response = await self.client.post("/api/amoeba/turn", headers=self.owner,
            json={"message": "Check owner@example.invalid", "route": "Overview"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("owner@example.invalid", response.text)
        job_id = "private-fixture-job"
        multimodal.save_details(identifier, multimodal.Details(subject="self", age=21, sex_male=0,
            use="new", adult_permission=True), self.owner["Authorization"])
        with closing(auth.db()) as connection, connection:
            connection.execute("""INSERT INTO report_jobs
                (job_id,session_id,owner_user_id,fingerprint,inputs_json,created_at,status,phase,error)
                VALUES (?,?,?,'fixture','{}','2026-11-29','running','preprocessing_mri','private diagnostic')""",
                (job_id, identifier, "owner"))
            run = ("private-run", "owner", analysis["participant_id"], identifier)
            connection.execute("""INSERT INTO analysis_runs
                (run_id,owner_user_id,participant_id,session_id,status,started_at)
                VALUES (?,?,?,?,'completed','2026-11-29')""", run)
            connection.execute("""INSERT INTO classification_reports
                (report_id,run_id,owner_user_id,participant_id,session_id,model_version,created_at,report_json)
                VALUES ('private-report',?,?,?,?,'AMFN-Model-3','2026-11-29','{}')""", run)
        _, report_context = amoeba.workspace_context("owner", "Analysis", "private-report")
        self.assertEqual(report_context, {"page": "Analysis", "report_available": True, "classification_available": True})
        for route, foreign_id in (("Analysis progress", job_id), ("Analysis", "private-report")):
            denied = await self.client.post("/api/amoeba/turn", headers=self.other,
                json={"message": "Show progress", "route": route, "analysis_id": foreign_id})
            self.assertEqual(denied.status_code, 404)
        prompts = []

        async def generation(messages):
            prompts.append(str(messages))
            yield "Open the file checks.", "stop"

        with patch.object(amoeba, "_provider_events", generation):
            response = await self.client.post("/api/amoeba/turn", headers=self.owner,
                json={"message": "Why did the upload fail?", "route": "Multimodal analysis", "analysis_id": identifier})
            self.assertEqual(response.status_code, 202)
            stream = await self.client.get("/api/amoeba/stream", headers=self.owner)
            self.assertIn("Open the file checks.", stream.text)
        self.assertIn("consent_status", prompts[0])
        self.assertIn("preprocessing_mri", prompts[0])
        self.assertIn("cognitive_tasks_saved", prompts[0])
        for private_value in (identifier, analysis["participant_id"], job_id, "private diagnostic",
                              "owner@example.invalid", "Private owner"):
            self.assertNotIn(private_value, prompts[0])

    async def test_report_opt_in_comparison_and_prompt_history_are_account_scoped(self):
        def create_report(report_id, owner, headers, date, score, subject="self"):
            session = participants.create_workspace_analysis(
                participants.AnalysisCreate(analysis_type="multimodal"), headers["Authorization"])
            multimodal.save_details(session["session_id"], multimodal.Details(
                subject=subject, age=21, sex_male=0, use="new", adult_permission=True,
                authorized_use=subject == "other"), headers["Authorization"])
            record = {"report_type": "amfn_model3", "inference_status": "completed",
                      "score": score, "threshold": 0.82336, "decision": "NoDX",
                      "experimental_demo": True, "untrusted_detail": "private-path",
                      "behavior_score_provenance": {"metrics": {"flanker": {"accuracy": .8, "median_ms": 456,
                                                                           "trials": 20, "raw": [0, 1]}}}}
            run = ("run-" + report_id, owner, session["participant_id"], session["session_id"])
            with closing(auth.db()) as conn, conn:
                conn.execute("""INSERT INTO analysis_runs
                    (run_id,owner_user_id,participant_id,session_id,status,started_at)
                    VALUES (?,?,?,?,'completed',?)""", (*run, date))
                conn.execute("""INSERT INTO classification_reports
                    (report_id,run_id,owner_user_id,participant_id,session_id,model_version,created_at,report_json)
                    VALUES (?,?,?,?,?,'AMFN-Model-3-experimental-demo',?,?)""", (report_id, *run, date, json.dumps(record)))

        create_report("current", "owner", self.owner, "2026-11-29", .41)
        create_report("previous", "owner", self.owner, "2026-11-27", .31)
        create_report("other-subject", "owner", self.owner, "2026-11-28", .99, subject="other")
        create_report("unrelated", "other", self.other, "2026-11-28", .98)
        route = "/api/amoeba/turn"
        request = {"message": "Explain my results", "route": "Analysis", "analysis_id": "current"}
        unavailable = await self.client.post(route, headers=self.other, json=request | {"report_access": "compare"})
        self.assertEqual(unavailable.status_code, 404)
        no_authority = await self.client.post(route, headers=self.owner, json=request | {
            "analysis_id": "other-subject", "report_access": "current"})
        self.assertEqual(no_authority.status_code, 409)
        prompts = []

        async def generation(messages):
            prompts.append(messages)
            yield "Shared values are research measurements.", "stop"

        with patch.object(amoeba, "_provider_events", generation):
            for mode in ("compare", None):
                response = await self.client.post(route, headers=self.owner, json=request | {"report_access": mode})
                self.assertEqual(response.status_code, 202, response.text)
                await self.client.get("/api/amoeba/stream", headers=self.owner)
        shared = prompts[0][0]["content"].split("Verified workspace status: ", 1)[1]
        summaries = json.loads(shared)["shared_report_summary"]
        self.assertEqual((summaries["current"]["score"], summaries["previous"]["score"]), (.41, .31))
        self.assertEqual(summaries["current"]["cognition"]["flanker"], {"accuracy": .8, "median_ms": 456, "trials": 20})
        self.assertNotIn("private-path", shared)
        self.assertNotIn("shared_report_summary", str(prompts[1]))
        self.assertNotIn("Shared values", str(prompts[1]))

    async def test_stops_preserve_partial_output_and_history_is_session_specific(self):
        started = asyncio.Event()

        async def generation(_):
            yield "Partial α", None
            started.set()
            await asyncio.Event().wait()

        with patch.object(amoeba, "_provider_events", generation):
            response = await self.client.post("/api/amoeba/turn", headers=self.owner,
                json={"message": "Explain EEG", "route": "Overview"})
            self.assertEqual(response.status_code, 202)
            await asyncio.wait_for(started.wait(), 2)
            response = await self.client.post("/api/amoeba/stop", headers=self.owner)
            self.assertEqual(response.status_code, 204)
        same = await self.client.get("/api/amoeba", headers=self.owner)
        self.assertEqual(same.json()["turns"][-1]["answer"], "Partial α")
        self.assertEqual(same.json()["turns"][-1]["status"], "stopped")
        for headers in (self.headers("owner"), self.other):
            self.assertEqual((await self.client.get("/api/amoeba", headers=headers)).json()["turns"], [])
        key,_ = amoeba.identity(self.owner["Authorization"])
        self.assertIn(key, amoeba.CONVERSATIONS)
        await self.client.post("/api/auth/signout", headers=self.owner)
        await asyncio.sleep(0)
        self.assertNotIn(key, amoeba.CONVERSATIONS)
        self.assertEqual((await self.client.get("/api/amoeba", headers=self.owner)).status_code, 401)

    async def test_draft_is_session_scoped_and_stale_writes_cannot_replace_it(self):
        private_draft = "Unsent text ñ"
        path = "/api/amoeba/draft"
        self.assertEqual((await self.client.put(path, json={"text": private_draft, "version": 9})).status_code, 401)
        for text, version in ((private_draft, 9), ("Stale write", 8)):
            response = await self.client.put(path, headers=self.owner, json={"text": text, "version": version})
            self.assertEqual(response.status_code, 204)
        response = await self.client.get("/api/amoeba", headers=self.owner)
        self.assertEqual(response.json(), {"turns": [], "draft": private_draft, "draftVersion": 9})
        for headers in (self.headers("owner"), self.other):
            self.assertEqual((await self.client.get("/api/amoeba", headers=headers)).json()["draft"], "")
        messages = []

        async def generation(prompt):
            messages.extend(prompt)
            yield "An answer.", "stop"

        with patch.object(amoeba, "_provider_events", generation):
            response = await self.client.post("/api/amoeba/turn", headers=self.owner,
                json={"message": "Hi", "route": "Overview"})
            self.assertEqual(response.status_code, 202)
            await self.client.get("/api/amoeba/stream", headers=self.owner)
        self.assertNotIn(private_draft, str(messages))
        await self.client.post("/api/auth/signout", headers=self.owner)
        await asyncio.sleep(0)
        sid = auth._session_claims(auth._bearer(self.owner["Authorization"]))["sid"]
        self.assertNotIn(("owner", sid), amoeba.CONVERSATIONS)
        self.assertEqual((await self.client.put(path, headers=self.owner, json={"text": "late", "version": 10})).status_code, 401)

    async def test_length_limit_appends_bounded_continuation(self):
        prompts = []

        async def generation(messages):
            prompts.append(messages)
            yield (("first " if len(prompts) == 1 else "second"), "length")

        with patch.object(amoeba, "_provider_events", generation):
            await self.client.post("/api/amoeba/turn", headers=self.owner, json={"message":"Explain fusion.", "route":"Overview"})
            await self.client.get("/api/amoeba/stream", headers=self.owner)
        self.assertEqual(len(prompts), 2)
        self.assertEqual(prompts[1][-2]["content"], "first ")
        response = await self.client.get("/api/amoeba", headers=self.owner)
        self.assertEqual(response.json()["turns"][0]["answer"], "first second")
        self.assertEqual(response.json()["turns"][0]["status"], "incomplete")
