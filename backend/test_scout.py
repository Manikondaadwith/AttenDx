import unittest

from main import safe_report_context, scout_system_message


class ScoutContextTests(unittest.TestCase):
    def test_context_keeps_condition_values_and_removes_event_streams(self):
        fixture = {
            "assessment": {"assessment_id": "synthetic-fixture", "report_version": 1},
            "saat": {
                "conditions": {
                    "sustained_attention": {"hits": 8, "targets": 10, "hitRate": 0.8},
                    "inhibitory_control": {"falseAlarms": 2, "nonTargets": 8, "falseAlarmRate": 0.25},
                },
                "raw_events": [{"stimulus_id": "must-not-be-forwarded"}],
            },
        }
        safe = safe_report_context(fixture)
        self.assertEqual(safe["saat"]["conditions"]["sustained_attention"]["hitRate"], 0.8)
        self.assertEqual(safe["saat"]["conditions"]["inhibitory_control"]["falseAlarmRate"], 0.25)
        self.assertNotIn("raw_events", safe["saat"])
        self.assertNotIn("must-not-be-forwarded", str(safe))

    def test_system_prompt_preserves_missing_value_and_diagnostic_limits(self):
        prompt = scout_system_message({"eeg": None, "model": {"status": "unavailable"}})
        self.assertIn("Missing and null values mean unavailable, never zero", prompt)
        self.assertIn("Do not assign ADHD likelihood, diagnosis, or severity", prompt)
        self.assertIn('"eeg": null', prompt)


if __name__ == "__main__":
    unittest.main()
