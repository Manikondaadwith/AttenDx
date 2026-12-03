"""Regression tests for local Amoeba answers using synthetic saved reports."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException

import amoeba_context as context


class AmoebaSavedReportTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.database = self.folder / "reports.sqlite"
        with closing(sqlite3.connect(self.database)) as conn:
            conn.executescript("""
                CREATE TABLE analysis_runs (run_id, owner_user_id, session_id, status);
                CREATE TABLE classification_reports (report_id, run_id, owner_user_id, session_id, report_json);
                INSERT INTO analysis_runs VALUES
                    ('run1', 'owner', 'session1', 'completed'),
                    ('run2', 'owner', 'session2', 'completed');
            """)
            report = {
                "report_type": "amfn_model3", "inference_status": "completed",
                "decision": "ADHD", "score": .912345, "threshold": .8233600276082677,
                "base": {"EEG_A": .61, "MRI_VBM": .59}, "behavioral_score": .63,
                "scientific_qc": {"eeg": {"eyes_closed_clean_seconds": 125}},
                "behavior_score_provenance": {"kind": "original_hbn_nih7"},
                "cognition": {
                    "focus": {"metrics": [["NIH7 Flanker score", 112.5]]},
                    "flexibility": {"metrics": [["NIH7 Card Sort score", 108.0]]},
                },
            }
            proxy = {**report, "decision": "NoDX", "score": .56,
                     "behavior_score_provenance": {"kind": "browser_proxy"}}
            conn.executemany("INSERT INTO classification_reports VALUES (?, ?, ?, ?, ?)", [
                ("original", "run1", "owner", "session1", json.dumps(report)),
                ("proxy", "run2", "owner", "session2", json.dumps(proxy)),
            ])
            conn.commit()

        def db():
            conn = sqlite3.connect(self.database)
            conn.row_factory = sqlite3.Row
            return conn

        # NIH rows above represent the already-enriched display contract, not
        # real participant data, and require no external source or scoring.
        self.enterContext(patch.object(context, "db", db))
        self.enterContext(patch("participants.enrich_original_nih_display",
                                side_effect=lambda _conn, _row, _rid, report: report))

    def answer(self, question, *, report_id="original", owner="owner"):
        topics = context.report_question_topics(question)
        self.assertTrue(topics, "A saved-report question must not need general chat")
        return context.local_report_answer(owner, report_id, topics)

    def test_task_score_never_falls_back_to_classification(self):
        for question, expected, other in (
            ("What is my Flanker score?", "112.5", "108.0"),
            ("What is my Card Sort score?", "108.0", "112.5"),
            ("NIH Flanker score?", "112.5", "108.0"),
            ("What does my Flanker score mean?", "112.5", "108.0"),
        ):
            with self.subTest(question=question):
                answer = self.answer(question)
                self.assertIn(expected, answer)
                self.assertNotIn(other, answer)
                self.assertNotIn("Combined result", answer)

    def test_academic_nih_questions_do_not_select_saved_measurements(self):
        self.assertEqual((), context.report_question_topics("How is the NIH Flanker score calculated?"))
        self.assertEqual((), context.report_question_topics("What does a Card Sort score mean in general?"))

    def test_browser_proxy_is_not_an_original_nih_score(self):
        answer = self.answer("What is my Card Sort score?", report_id="proxy")
        self.assertIn("No verified original NIH7 Card Sort score", answer)
        self.assertNotIn("108.0", answer)
        self.assertNotIn("Combined result", answer)

    def test_modality_component_scores_exclude_combined_score_and_trial_ids(self):
        answer = self.answer("What are my modality scores?")
        self.assertIn("EEG 0.610; MRI 0.590; Cognitive 0.630", answer)
        for value in ("0.912", "EEG_A", "MRI_VBM"):
            self.assertNotIn(value, answer)

    def test_threshold_display_uses_frozen_value_before_rounding(self):
        answer = self.answer("What is my report classification?")
        self.assertIn("threshold 0.823360", answer)
        self.assertNotIn("AI provider", answer)
        self.assertNotIn("Groq", answer)

    def test_band_power_matches_report_summary_and_stays_owner_scoped(self):
        # Same production summary as the ready card. Reject the excluded
        # electrode instead of averaging it into the synthetic EEG band power.
        artifact = {
            "bands": {"alpha": [8, 13]},
            "sensors": [{"id": "kept", "status": "accepted"}, {"id": "excluded", "status": "excluded"}],
            "conditions": {"EC": {"kept": {"relative": {"alpha": .44}},
                                  "excluded": {"relative": {"alpha": .88}}}},
        }
        (self.folder / "eeg.json").write_text(json.dumps(artifact))
        with patch("report_visual_api.artifact_folder", return_value=self.folder) as folder:
            question = "What is my EEG alpha band power?"
            with self.assertRaises(HTTPException) as denied:
                self.answer(question, owner="other")
            self.assertEqual(denied.exception.status_code, 404)
            folder.assert_not_called()
            answer = self.answer(question)
            self.assertIn("Eyes closed relative EEG band power", answer)
            self.assertIn("alpha 44.0%", answer)
            self.assertNotIn("66.0%", answer)
            self.assertEqual(folder.call_args.args[1]["owner_user_id"], "owner")
            self.assertEqual(folder.call_args.args[1]["session_id"], "session1")

    def test_missing_band_artifact_is_reported_without_guessing(self):
        with patch("report_visual_api.artifact_folder", return_value=None):
            answer = self.answer("What is my EEG alpha band power?", report_id="proxy")
        self.assertIn("No saved EEG band-power measurements", answer)
        self.assertNotIn("Combined result", answer)

