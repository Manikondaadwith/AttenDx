import ast
from contextlib import closing
import importlib.util
import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from email.message import EmailMessage
import httpx

import amoeba_context
from cognitive_statistics import summarize
from browser_proxy import composite
from mail_delivery import DeliveryUncertain
import participants
import report_jobs

OVERLAY = Path(__file__).resolve().parents[1] / "deployment/huggingface-overrides"


def override(name):
    spec = importlib.util.spec_from_file_location("release_" + name, OVERLAY / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TargetedReleaseTests(unittest.TestCase):
    def test_descriptive_summary_uses_the_same_accuracy_as_the_proxy(self):
        event = {"task_name": "flanker", "trial_valid": True, "is_scored": True, "response": "left",
                 "target_direction": "left", "expected_response": "left", "reaction_time_ms": 200,
                 "condition": "congruent", "is_correct": True}
        events = [event, dict(event, response="right", reaction_time_ms=100)]
        metrics = summarize(events)["flanker"]
        self.assertEqual(metrics["attendx_flanker_accuracy_overall"], composite(events, "flanker")["accuracy"])
        self.assertEqual(metrics["attendx_flanker_median_rt_correct_ms"], 200)

    def test_cloud_email_worker_ignores_scientific_readiness(self):
        cloud = override("report_jobs")

        def cognitive():
            cloud._stop.set()
            return True

        with (patch("cognitive_mail.deliver_cognitive_next", side_effect=cognitive) as standalone,
              patch.object(cloud, "deliver_next", return_value=True) as combined,
              patch.object(cloud, "run_next") as science):
            cloud._work_loop(False, cloud._mail_wake, lambda: self.fail("Unexpected science gate"))
        standalone.assert_called_once()
        combined.assert_called_once()
        science.assert_not_called()

    def test_cloud_gmail_ambiguous_response(self):
        gmail = override("gmail_transport")
        token = httpx.Response(200, json={"access_token": "fixture"})
        with patch.dict("os.environ", dict.fromkeys(["GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET",
                         "GMAIL_REFRESH_TOKEN", "GMAIL_FROM_EMAIL"], "fixture@example.invalid")):
            for failure in (httpx.ReadTimeout("fixture"),
                            httpx.Response(503, request=httpx.Request("POST", "https://example.invalid"))):
                with patch.object(gmail.httpx, "Client") as client:
                    client.return_value.__enter__.return_value.post.side_effect = [
                        httpx.Response(200, request=httpx.Request("POST", "https://example.invalid"), json=token.json()), failure]
                    with self.assertRaises(DeliveryUncertain):
                        gmail.send_gmail(EmailMessage())

    def test_diagnostics_distinguish_live_capabilities_from_read_only_probe(self):
        from types import SimpleNamespace
        source = ast.parse((OVERLAY / "app.py").read_text())
        definition = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == "deployment_check")
        definition.decorator_list = []
        storage = SimpleNamespace(ismount=lambda _: True)
        namespace = {"paths": [], "tables": [], "runtime_blocker": lambda: "MRI unavailable",
                     "email_worker_running": lambda: True, "os": SimpleNamespace(path=storage),
                     "__import__": lambda _: SimpleNamespace(enabled=lambda: False)}
        exec(compile(ast.Module(body=[definition], type_ignores=[]), "app.py", "exec"), namespace)
        self.assertEqual(namespace["deployment_check"](), {
            "status":"PASS", "api_paths":0, "database_tables":0, "unauthenticated_access_checks":"PASS",
            "report_worker_enabled":False, "persistent_storage_mounted":True, "recording_uploads_enabled":False,
            "email_worker_running":True, "diagnostic_mode":"read_only",
        })

    def test_nih_enrichment_matches_web_mail_and_local_explanation(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.row_factory = sqlite3.Row
            conn.executescript("""
                CREATE TABLE report_jobs (report_id, owner_user_id, session_id, status, kind, inputs_json);
                CREATE TABLE classification_reports (report_id, run_id, owner_user_id, session_id, created_at, report_json);
                CREATE TABLE analysis_runs (run_id, owner_user_id, session_id, status);
                INSERT INTO analysis_runs VALUES ('run','owner','session','completed');
            """)
            report = {"report_type":"amfn_model3", "inference_status":"completed", "simulated":False,
                      "behavior_score_provenance":{"kind":"original_hbn_nih7"}, "behavior_source_id":"source",
                      "participant_id":"fixture", "decision":"NoDX", "score":0.7, "threshold":0.8233600276082677}
            snapshot = {"session_id":"session", "participant_id":"fixture", "behavior_source_id":"source",
                        "behavior":{"protocol":"HBN_ACE_SAAT", "rt_representation":"original_HBN_source",
                                    "NIH7_Flanker":112.5, "NIH7_Card":97}}
            conn.execute("INSERT INTO classification_reports VALUES ('report','run','owner','session','2026-11-29',?)",
                         (json.dumps(report),))
            conn.execute("INSERT INTO report_jobs VALUES ('report','owner','session','completed','multimodal',?)",
                         (json.dumps(snapshot),))
            row = conn.execute("SELECT * FROM classification_reports").fetchone()
            original = participants.enrich_original_nih_display(conn, row, "report", report)
            self.assertIn(["NIH7 Flanker score", "112.5"], original["cognition"]["focus"]["metrics"])
            with (patch.object(report_jobs, "render_pdf", return_value=b"%PDF-fixture\n%%EOF") as render,
                  patch("report_visual_api.artifact_folder", return_value=None)):
                self.assertEqual(report_jobs.report_mail_pdf(conn, "report", "owner"), b"%PDF-fixture\n%%EOF")
                self.assertEqual(render.call_args.args[0], original)
                with self.assertRaises(ValueError):
                    report_jobs.report_mail_pdf(conn, "report", "other")
            snapshot["behavior_evidence"] = {"operator_reference":"Authenticated owner attestation"}
            conn.execute("UPDATE report_jobs SET inputs_json=?", (json.dumps(snapshot),))
            self.assertEqual(participants.enrich_original_nih_display(conn, row, "report", original)
                             ["behavior_score_provenance"]["kind"], "owner_attested_unverified")
            conn.execute("UPDATE report_jobs SET inputs_json=?", (json.dumps({k:v for k,v in snapshot.items() if k != "behavior_evidence"}),))
            with patch.object(amoeba_context, "db", return_value=conn):
                response = amoeba_context.local_report_answer("owner", "report", "Explain my cognitive results")
                self.assertIn("NIH7 Flanker score 112.5", response)
                self.assertIn("NIH7 Card Sort score 97", response)
