from contextlib import closing, ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import auth
import main
from report_jobs import FOCUS_VERSION, RESEARCH_FOCUS_VERSION, SHORT_FOCUS_VERSION


class FocusPersistenceTests(unittest.TestCase):
    def test_completed_attempt_is_owned_and_pdf_is_cached(self):
        with ExitStack() as stack:
            folder = Path(stack.enter_context(TemporaryDirectory()))
            stack.enter_context(patch.object(auth, "DB_PATH", folder / "focus.sqlite"))
            stack.enter_context(patch.dict("os.environ", {"AUTH_TOKEN_SECRET":"focus-fixture-signing-secret"}))
            with closing(auth.db()) as db, db:
                for name in ("owner","other"):
                    db.execute("INSERT INTO users (email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,1,?)",
                               (name+"@example.invalid", name, "PT-"+name, "", name))
            def headers(name):
                return {"Authorization":"Bearer "+auth.token_for(name+"@example.invalid", name, "PT-"+name)}
            client = stack.enter_context(closing(TestClient(main.app)))
            owner = headers("owner")
            session = client.post("/api/workspace-analyses", headers=owner, json={
                "analysis_type":"cognitive", "cognitive_acknowledged":True,
            }).json()
            self.assertEqual(session["consent_status"],"acknowledged")
            events = [
                dict(task_name="saat",condition=condition,trial_index=i,is_scored=True,trial_valid=True,
                     stimulus_position="upper" if i<=targets else "lower")
                for condition,targets in [("sustained_attention",28),("inhibitory_control",12)]
                for i in range(1,41)
            ] + [
                dict(task_name=task,trial_index=i,is_scored=True,trial_valid=True)
                for task,count in [("flanker",20),("card_sort",16)] for i in range(1,count+1)
            ]
            attempt = dict(session_id="focus-attempt",assessment_session_id=session["session_id"],
                           participant_id=session["participant_id"],task_version=FOCUS_VERSION,status="completed",
                           started_at="2026-11-27T10:00:00Z",completed_at="2026-11-27T10:04:00Z",
                           data={"events":events[:-1]})
            self.assertEqual(client.post("/api/behavioral-sessions",headers=owner,json=attempt).status_code,422)
            attempt["data"]["events"]=events
            self.assertEqual(client.post("/api/behavioral-sessions",headers=owner,json=attempt).status_code,200)
            url="/api/assessment-sessions/"+session["session_id"]+"/cognitive-pdf"
            self.assertEqual(client.get(url,headers=headers("other")).status_code,404)
            first=client.get(url,headers=owner)
            self.assertTrue(first.content.startswith(b"%PDF"))
            self.assertEqual(client.get(url,headers=owner).content,first.content)

    def test_short_checkpoint_is_owned_and_preserves_only_completed_blocks(self):
        with ExitStack() as stack:
            folder = Path(stack.enter_context(TemporaryDirectory()))
            stack.enter_context(patch.object(auth, "DB_PATH", folder / "focus.sqlite"))
            stack.enter_context(patch.dict("os.environ", {"AUTH_TOKEN_SECRET": "focus-fixture-signing-secret"}))
            with closing(auth.db()) as conn, conn:
                for name in ("owner", "other"):
                    conn.execute("INSERT INTO users (email,name,participant_id,password_hash,created_at,user_id) VALUES (?,?,?,?,1,?)",
                                 (name+"@example.invalid", name, "PT-"+name, "", name))
            client = stack.enter_context(closing(TestClient(main.app)))
            owner, other = [{"Authorization": "Bearer "+auth.token_for(name+"@example.invalid", name, "PT-"+name)}
                            for name in ("owner", "other")]
            path = "/api/focus-checkpoints"
            def start():
                parent = client.post("/api/workspace-analyses", headers=owner, json={
                    "analysis_type": "cognitive", "cognitive_acknowledged": True,
                }).json()
                return client.post(path, headers=owner, json={"assessment_id": parent["session_id"]}).json()

            first, second = start(), start()
            first_path = f"{path}/{first['attempt_id']}"
            second_path = f"{path}/{second['attempt_id']}"
            self.assertEqual(first["version"], SHORT_FOCUS_VERSION)
            self.assertEqual([row["attempt_id"] for row in client.get(path, headers=owner).json()],
                             [second["attempt_id"], first["attempt_id"]])
            self.assertEqual(client.get(path, headers=other).json(), [])
            self.assertEqual(client.post(first_path+"/claim", headers=other, json={"revision": 0}).status_code, 404)
            repeated = client.post(path, headers=owner, json={"assessment_id": first["assessment_id"]}).json()
            self.assertFalse(repeated["created"])
            self.assertEqual(repeated["attempt_id"], first["attempt_id"])

            revision = client.post(first_path+"/claim", headers=owner, json={"revision": 0}).json()["revision"]
            self.assertEqual(client.delete(first_path, headers=owner, params={"revision": 0}).status_code, 409)
            events = [dict(task_name="saat", condition=condition, trial_index=i, is_scored=True, trial_valid=True,
                           stimulus_position="upper" if i<=targets else "lower")
                      for condition, targets in (("sustained_attention", 14), ("inhibitory_control", 6))
                      for i in range(1, 21)]
            snapshot = dict(revision=revision, elapsed_ms=48_000, events=events[:-1])
            self.assertEqual(client.put(first_path, headers=owner, json=snapshot).status_code, 422)
            snapshot["events"] = events
            self.assertEqual(client.put(first_path, headers=owner, json=snapshot).json()["completed_tasks"], 1)
            recovered = client.post(first_path+"/claim", headers=owner, json={"revision": revision}).json()
            self.assertEqual(recovered["events"], events)
            self.assertEqual(client.put(first_path, headers=owner, json=snapshot).status_code, 409)
            self.assertEqual(client.delete(second_path, headers=owner, params={"revision": 0}).status_code, 204)
            self.assertEqual([row["attempt_id"] for row in client.get(path, headers=owner).json()], [first["attempt_id"]])

    def test_research_protocol_is_versioned_and_persists_experimental_scores(self):
        import json
        with TemporaryDirectory() as folder, patch.object(auth, "DB_PATH", Path(folder)/"research.sqlite"), patch.dict(
                "os.environ", {"AUTH_TOKEN_SECRET":"focus-fixture-signing-secret"}):
            with closing(auth.db()) as conn,conn:
                conn.execute("INSERT INTO users(email,name,participant_id,password_hash,created_at,user_id) VALUES('owner@example.invalid','Owner','PT-owner','',1,'owner')")
            owner={"Authorization":"Bearer "+auth.token_for("owner@example.invalid","owner","PT-owner")}
            with closing(TestClient(main.app)) as client:
                parent=client.post("/api/workspace-analyses",headers=owner,json={"analysis_type":"cognitive","cognitive_acknowledged":True}).json()
                checkpoint=client.post("/api/focus-checkpoints",headers=owner,json={
                    "assessment_id":parent["session_id"],"protocol_version":RESEARCH_FOCUS_VERSION,"claim_new":True}).json()
                self.assertTrue(checkpoint["claimed"])
                self.assertEqual(checkpoint["revision"],1)
                reopened=client.post("/api/focus-checkpoints",headers=owner,json={"assessment_id":parent["session_id"],"protocol_version":RESEARCH_FOCUS_VERSION,"claim_new":True}).json()
                self.assertFalse(reopened["claimed"])
                self.assertEqual(reopened["revision"],1)
                self.assertEqual(checkpoint["version"],RESEARCH_FOCUS_VERSION)
                attention=[dict(task_name="saat",condition=condition,trial_index=i,is_scored=True,trial_valid=True,
                                stimulus_position="upper" if i<=target else "lower")
                           for condition,target in (("sustained_attention",28),("inhibitory_control",12)) for i in range(1,41)]
                events=attention+[dict(task_name=task,trial_index=i,is_scored=True,trial_valid=True,
                                       expected_response="left",response="left",is_correct=True,
                                       condition="incongruent",reaction_time_ms=675)
                                  for task,count in (("flanker",20),("card_sort",30)) for i in range(1,count+1)]
                path=f"/api/focus-checkpoints/{checkpoint['attempt_id']}"
                saved=client.put(path, headers=owner, json={"revision":1,"elapsed_ms":230000,"events":events})
                self.assertEqual(saved.json()["completed_tasks"],3,saved.text)
                response=client.post("/api/behavioral-sessions",headers=owner,json={
                    "session_id":checkpoint["attempt_id"],"assessment_session_id":parent["session_id"],
                    "participant_id":parent["participant_id"],"task_version":RESEARCH_FOCUS_VERSION,
                    "status":"completed","started_at":"2025-01-01T00:00:00Z","completed_at":"2025-01-01T00:04:00Z",
                    "checkpoint_revision":1,"data":{"events":events}})
                self.assertEqual(response.status_code,200,response.text)
            with closing(auth.db()) as conn:
                stored=json.loads(conn.execute("SELECT payload_json FROM behavioral_sessions").fetchone()[0])
                self.assertEqual(stored["events"],events)
                self.assertFalse(stored["experimental"]["model_compatible"])
                self.assertEqual(stored["experimental"]["flanker"]["scored"],20)


if __name__ == "__main__":
    unittest.main()
