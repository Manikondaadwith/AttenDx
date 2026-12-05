"""Owner-scoped presentation cache and route-policy regression tests."""
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch

from starlette.datastructures import QueryParams

import assessment_policy
import pdf_delivery

OVERLAY = Path(__file__).resolve().parents[1] / "deployment/huggingface-overrides"


class PdfDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE classification_reports(report_id,owner_user_id,run_id,session_id,report_json,created_at);
        CREATE TABLE analysis_runs(run_id,status);
        INSERT INTO analysis_runs VALUES ('1','completed');
        INSERT INTO classification_reports VALUES ('report','owner','1','assessment','{}','2026-01-01');
        CREATE TABLE assessment_sessions(session_id,owner_user_id,participant_id,analysis_type,status,consent_status,consent_data_json);
        CREATE TABLE multimodal_intake(session_id,age,sex_male);
        INSERT INTO assessment_sessions VALUES ('assessment','owner','participant','cognitive','behavior_completed','acknowledged','{}');
        CREATE TABLE behavioral_sessions(session_id,owner_user_id,participant_id,assessment_session_id,
                 status,completed_at,task_version,payload_json,created_at,cognitive_pdf);
        INSERT INTO behavioral_sessions VALUES ('old','owner','participant','assessment','completed','2026-01-01','fixture','{}',1,x'255044462d6f6c640a2525454f46');
        INSERT INTO behavioral_sessions VALUES ('new','owner','participant','assessment','completed','2026-01-02','fixture','{}',2,NULL);
        """)

    def test_wrong_owner_does_not_create_cache(self):
        with patch("cognitive_reuse.render_cognitive_pdf") as renderer:
            self.assertIsNone(pdf_delivery.saved_cognitive_pdf(self.db, "assessment", "other"))
            self.assertIsNone(pdf_delivery.saved_report_pdf(self.db, "report", "other", renderer))
            renderer.assert_not_called()
        self.assertNotIn(pdf_delivery.COGNITIVE_PRESENTATION, pdf_delivery._columns(self.db, "behavioral_sessions"))
        self.assertNotIn(pdf_delivery.PRESENTATION, pdf_delivery._columns(self.db, "classification_reports"))

    def test_exact_attempt_legacy_pdf_and_new_presentation(self):
        from cognitive_reuse import verify_browser_pdf
        revised = b"%PDF-new\n%ATTENDX-COGNITIVE-V1 old\nstartxref\n0\n%%EOF"
        original = self.db.execute("SELECT cognitive_pdf FROM behavioral_sessions WHERE session_id='old'").fetchone()[0]
        self.db.execute("ALTER TABLE behavioral_sessions ADD COLUMN presentation_pdf_v2 BLOB")
        earlier = revised.replace(b"%PDF-new", b"%PDF-v2")
        self.db.execute("UPDATE behavioral_sessions SET presentation_pdf_v2=? WHERE session_id='old'", (earlier,))
        with (patch("cognitive_reuse.render_cognitive_pdf", return_value=revised) as renderer,
              patch("report_jobs.complete_tasks", return_value=True)):
            self.assertEqual(pdf_delivery.saved_cognitive_pdf(self.db, "assessment", "owner", attempt_id="old"), revised)
            self.assertEqual(pdf_delivery.saved_cognitive_pdf(self.db, "assessment", "owner", attempt_id="old"), revised)
            self.assertIsNone(pdf_delivery.saved_cognitive_pdf(self.db, "assessment", "owner", attempt_id="absent"))
            renderer.assert_called_once()
            self.assertEqual(renderer.call_args.args, ("assessment", "old", {}, "2026-01-01", "fixture"))
            self.assertEqual(renderer.call_args.kwargs["participant_id"], "participant")
        self.assertEqual(self.db.execute("SELECT cognitive_pdf FROM behavioral_sessions WHERE session_id='old'").fetchone()[0], original)
        source = {"source_id":"browser-proxy-old","source_kind":"browser"}
        for pdf in (original, earlier, revised):
            self.assertEqual(verify_browser_pdf(self.db, {"owner_user_id":"owner"}, [source], pdf), source)
        self.assertIsNone(verify_browser_pdf(self.db, {"owner_user_id":"other"}, [], revised))

    def test_multimodal_cache_keeps_immutable_report_json(self):
        pdf = b"%PDF-synthetic\n%%EOF"
        from unittest.mock import Mock
        renderer = Mock(return_value=pdf)
        with (patch("participants.enrich_original_nih_display", return_value={"decision":"NoDX"}),
              patch("report_visual_api.artifact_folder", return_value=None)):
            self.assertEqual(pdf_delivery.saved_report_pdf(self.db, "report", "owner", renderer), pdf)
            self.assertEqual(pdf_delivery.saved_report_pdf(self.db, "report", "owner", renderer), pdf)
        renderer.assert_called_once()
        self.assertEqual(self.db.execute("SELECT report_json FROM classification_reports").fetchone()[0], "{}")
        self.assertEqual(pdf_delivery.pdf_headers("test.pdf", True)["Content-Disposition"], 'inline; filename="test.pdf"')
        self.assertEqual(pdf_delivery.pdf_headers("test.pdf")["Cache-Control"], "private, no-store")

    def test_local_and_cloud_allow_only_scoped_report_queries(self):
        spec = importlib.util.spec_from_file_location("cloud_policy", OVERLAY / "assessment_policy.py")
        cloud = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cloud)
        for policy in (assessment_policy, cloud):
            report = "/api/reports/test/pdf"
            cognitive = "/api/assessment-sessions/test/cognitive-pdf"
            self.assertEqual(policy.match_route("GET", report, QueryParams("preview=true")), (0, "pdf"))
            associated = "/api/reports/test/cognitive-pdf"
            start = "/api/analysis-sessions/test"
            self.assertEqual(policy.match_route("GET", associated, QueryParams("preview=true")), (0, "pdf"))
            self.assertIsNone(policy.match_route("GET", associated, QueryParams("attempt=another")))
            self.assertIsNone(policy.match_route("POST", associated, QueryParams()))
            self.assertEqual(policy.match_route("POST", start, QueryParams("expected_source=browser-proxy-test")), (0, "json"))
            self.assertIsNone(policy.match_route("POST", start, QueryParams("expected_source=x&expected_source=y")))
            self.assertEqual(policy.match_route("GET", cognitive, QueryParams("preview=true&attempt=run-1")), (0, "pdf"))
            self.assertEqual(policy.match_route("GET", "/api/assessment-sessions/test", QueryParams("attempt=run-1")), (0, "json"))
            for url, query in ((report, "attempt=run-1"), (report,"preview=1"), (report,"preview=true&preview=true"),
                               (cognitive,"attempt=bad/path"), (cognitive,"unrelated=on")):
                self.assertIsNone(policy.match_route("GET", url, QueryParams(query)))

    def test_cloud_adapter_only_allows_fixed_additive_migrations(self):
        # Inspect the adapter's real execute method without opening a live stream.
        import ast
        tree = ast.parse((OVERLAY / "turso_adapter.py").read_text())
        assign = next(n for n in tree.body if isinstance(n, ast.Assign) and n.targets[0].id == "_PDF_CACHE_MIGRATIONS")
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Connection")
        execute = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "execute")
        namespace = {"sqlite3":sqlite3}
        exec(compile(ast.Module(body=[assign, execute], type_ignores=[]), "turso_adapter.py", "exec"), namespace)
        from types import SimpleNamespace
        c = SimpleNamespace(in_transaction=True, _execute=lambda sql,args,write:(sql,write))
        for target in ("classification_reports", "behavioral_sessions"):
            self.assertTrue(namespace["execute"](c, f"ALTER TABLE {target} ADD COLUMN presentation_pdf_v2 BLOB")[1])
        for sql in ("ALTER TABLE behavioral_sessions ADD COLUMN presentation_pdf_v3 BLOB",
                    "ALTER TABLE amfn_behavior_sources ADD COLUMN presentation_pdf_v3 BLOB",
                    "ALTER TABLE amfn_behavior_sources ADD COLUMN presentation_sha256_v3 TEXT"):
            self.assertTrue(namespace["execute"](c, sql)[1])
        for sql in ("ALTER TABLE users ADD COLUMN extra BLOB", "ALTER TABLE classification_reports ADD COLUMN presentation_pdf_v3 BLOB",
                    "DROP TABLE classification_reports", "PRAGMA table_info(users)"):
            with self.assertRaises(sqlite3.NotSupportedError):
                namespace["execute"](c, sql)
