"""Universal cognitive PDF measurements and original-document isolation."""
from io import BytesIO
from pathlib import Path
import unittest

from pypdf import PdfReader

from cognitive_reuse import pdf_attempt, render_cognitive_pdf
from report_jobs import RESEARCH_FOCUS_VERSION
from report_pdf import render_imported_cognitive_pdf
from test_report_pdf import DATE

REPORT_DATE = "2026-01-02T13:00:00+00:00"
ATTEMPT = "synthetic-attempt"
ASSESSMENT = "ADX-SYNTHETIC0001"
PARTICIPANT = "PT-SYNTHETIC00001"


def imported_data():
    # Synthetic; none of the values or identifiers came from a participant.
    trials = ([{"outcome": "hit", "rt": rt} for rt in (300, 322)]
              + [{"outcome": "miss", "rt": None}]
              + [{"outcome": "correct rejection", "rt": None}] * 37)
    return {"age": 12.7, "NIH7_Flanker": 85, "NIH7_Card": 103.5, "sustained": trials,
            "impulsive": [{"outcome": "correct rejection", "rt": None}] * 40,
            "score_provenance": {"kind": "original_hbn_nih7", "visit_verified": False}}


def browser_data():
    attention = {"hitRate": 1, "hits": 4, "targets": 4, "omissions": 0, "falseAlarms": 0,
                 "falseAlarmRate": 0, "correctRejections": 36, "medianReactionTimeMs": 342,
                 "reactionTimeStandardDeviationMs": 65, "signalDetection": {"dPrime": 1.82}, "validTrials": 40}
    tasks = {
        "saat": {"conditions": {"sustained_attention": attention, "inhibitory_control": attention}},
        "flanker": {"attendx_flanker_accuracy_overall": 1, "attendx_flanker_median_rt_correct_ms": 410,
                    "attendx_flanker_accuracy_congruent": 1, "attendx_flanker_accuracy_incongruent": 1,
                    "attendx_flanker_congruency_rt_cost_ms": 0, "attendx_flanker_omission_count": 0,
                    "attendx_flanker_scored_trial_count": 20},
        "card_sort": {"attendx_dccs_accuracy_overall": 1, "attendx_dccs_median_rt_correct_ms": 480,
                      "attendx_dccs_accuracy_switch": 1, "attendx_dccs_accuracy_repeat": 1,
                      "attendx_dccs_switch_cost_ms": 0, "attendx_dccs_omission_count": 0,
                      "attendx_dccs_perseverative_error_count": 0, "attendx_dccs_scored_trial_count": 30},
    }
    return {"task_summaries": tasks, "metadata": {"valid_trials": 130, "interrupted_trials": 0},
            "experimental": {"illustrative_scale_estimates": {"flanker": 87.15}}}


def specimens():
    return {
        "cognitive-universal-imported-synthetic.pdf": render_imported_cognitive_pdf(
            "unit-fixture", ASSESSMENT, imported_data(), REPORT_DATE, participant_id=PARTICIPANT, sex_male=0),
        "cognitive-universal-browser-synthetic.pdf": render_cognitive_pdf(
            ASSESSMENT, ATTEMPT, browser_data(), DATE, RESEARCH_FOCUS_VERSION, participant_id=PARTICIPANT,
            age=24, sex_male=1, generated_at=REPORT_DATE),
    }


class UniversalCognitivePDFTests(unittest.TestCase):
    def setUp(self):
        self.imported, self.browser = specimens().values()

    def text(self, pdf):
        one, = PdfReader(BytesIO(pdf)).pages
        return one.extract_text()

    def test_both_paths_use_same_visual_template_and_logo(self):
        for pdf in (self.imported, self.browser):
            page, = PdfReader(BytesIO(pdf)).pages
            self.assertEqual(len(page.images), 1)
            self.assertEqual(page.images[0].image.size, (192, 175))
            self.assertLess(len(pdf), 120_000)
            self.assertEqual(page.images[0].image.mode, "RGBA")
            text = page.extract_text()
            for label in ("AttenDx", "Cognitive Assessment", "Attention Performance", "Sustained Attention",
                          "Impulse Control", "Focus and Interference Control", "Cognitive Flexibility",
                          "Confidential assessment", "Page 1", ASSESSMENT, PARTICIPANT, "2026-01-02"):
                self.assertIn(label, text)
            for internal in ("HBN", "NIH7", "SAAT"):
                self.assertNotIn(internal, text)

    def test_imported_values_units_and_optional_provenance(self):
        text = self.text(self.imported)
        for label in ("Standardized Score", "85", "103.5", "311.0", "source units", "Female", "12",
                      "Recorded Trials", "0.0%", "cognitive assessment date", "not verified"):
            self.assertIn(label, text)
        for unrecorded in ("311.0 ms", "Experimental Browser Score Estimate", "Accuracy", "Sensitivity (d-prime)"):
            self.assertNotIn(unrecorded, text)
        self.assertIsNone(pdf_attempt(self.imported))

    def test_browser_values_zeros_and_estimates(self):
        text = self.text(self.browser)
        for label in ("2026-01-01", "Male", "24", "Sensitivity (d-prime)", "interrupted trials 0",
                      "0 ms", "342 ms", "87.15", "Experimental Browser Score Estimate"):
            self.assertIn(label, " ".join(text.split()))
        self.assertNotIn("Standardized Score", text)
        self.assertEqual(pdf_attempt(self.browser), ATTEMPT)

    def test_verified_import_does_not_expose_raw_identifier_or_mislabel_estimate(self):
        record = imported_data()
        record["score_provenance"] = {"kind": "estimated_from_original_computed_scores",
                                      "computed": {"flanker": 0, "card_sort": 4.5}}
        pdf = render_imported_cognitive_pdf("report", ASSESSMENT, record, REPORT_DATE,
                                            participant_id="DATASET-PRIVATE", assessment_date="2026-01-01")
        text = self.text(pdf)
        self.assertNotIn("DATASET-PRIVATE", text)
        self.assertNotIn("Standardized Score", text)
        self.assertIn("Recorded Computed Score\n0", text)
        self.assertIn("Experimental Score Estimate", text)
        self.assertIn("Cognitive Assessment Date\n2026-01-01", text)


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 2:
        folder = Path(sys.argv[1])
        folder.mkdir(exist_ok=True, parents=True)
        for name, pdf in specimens().items():
            (folder / name).write_bytes(pdf)
    else:
        unittest.main()
