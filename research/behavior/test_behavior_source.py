"""Exercise original extraction and frozen-roster guards, with no model training."""
import ast
import csv
import hashlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtri

SOURCE = Path(__file__).with_name("train_original_behavioral_study.py")
TREE = ast.parse(SOURCE.read_bytes())
NAMES = {"pid", "subset_csv", "raw_extract", "psych_fit", "psych_transform", "read_frozen_qc_ids"}
DEFINITIONS = ast.Module([node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name in NAMES], [])
assert len(DEFINITIONS.body) == len(NAMES)


class BehaviorSourceSmokeTest(unittest.TestCase):
    def test_original_extraction_and_psychometrics_with_synthetic_trials(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # These temporary identifiers are synthetic and exist only in the test.
            identifier = "NDAR" + "7" * 8
            nih = ["NIH7_Flanker", "NIH7_Card"]
            row = {"EID": identifier}
            schema = {}
            for condition in ("Sustained", "Impulsive"):
                families = {}
                for family in ("trial_accuracy", "response_window", "correct_button", "response_time"):
                    slots = {}
                    for trial in range(1, 41):
                        column = f"{condition}_{family}_trial{trial}"
                        slots[trial] = column
                        outcome = "hit" if trial <= 15 else "miss" if trial <= 20 else "false alarm" if trial <= 24 else "correct rejection"
                        row[column] = {
                            "trial_accuracy": outcome,
                            "response_window": 1000,
                            "correct_button": int(trial <= 20),
                            "response_time": 300 + trial if outcome == "hit" else 0,
                        }[family]
                    families[family] = slots
                schema[condition] = families
            pd.DataFrame([row]).to_csv(root / "saat.csv", index=False)
            pd.DataFrame([{"EID": identifier, nih[0]: 101, nih[1]: 108}]).to_csv(root/"nih.csv", index=False)
            pd.DataFrame([{"participant_id": identifier, "age": 12}]).to_csv(root/"age.tsv", sep="\t", index=False)
            fields = ["accuracy","omission_rate","commission_rate","dprime","criterion"]
            contrast = fields[:4]
            outcomes = [f"{c}_{f}" for c in ("sustained","impulsive") for f in fields] + [f"contrast_{f}" for f in contrast]
            ctx = dict(re=re, pd=pd, np=np, ndtri=ndtri, ID_RE=re.compile(r"NDAR[A-Z0-9]{8}(?![A-Z0-9])", re.I),
                       SAAT=root/"saat.csv", NIH=root/"nih.csv", AGE=root/"age.tsv", OUT=root,
                       NIH2=nih, NIH_ALL=nih, nih_orig={c:c for c in ["EID"]+nih},
                       schema=schema, original={c:c for c in row}, fields=fields, contrast=contrast,
                       OUTCOME=outcomes, VERIFIED_RT_UNITS=None, TASK_SPECS=[])
            exec(compile(DEFINITIONS, str(SOURCE), "exec"), ctx)
            data, audit, trials = ctx["raw_extract"](pd.DataFrame([{"participant_id": identifier, "target": 0}]), {identifier})
            assert data.loc[0, nih].tolist() == [101, 108]
            assert audit.loc[0,"impulsive_valid_rt"] == 15
            assert trials[identifier].shape == (2, 40)
            expected = ndtri(15.5 / 21) - ndtri(4.5 / 21)
            self.assertAlmostEqual(data.loc[0, "impulsive_dprime"], expected)
            self.assertAlmostEqual(data.loc[0, "impulsive_accuracy"], 31 / 40)
            ctx["TRIALS"] = trials
            fit = ctx["psych_fit"](data)
            fitted = ctx["psych_transform"](fit, data)
            self.assertTrue(np.isfinite(fitted.filter(regex=r"^impulsive_P_").to_numpy()).all())
            self.assertEqual(fitted.filter(regex=r"^impulsive_P_").shape[1], 5)

    def test_checkout_output_paths_refused_before_reading_inputs(self):
        repo = SOURCE.resolve().parents[2]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            alias = root / "checkout-alias"
            alias.symlink_to(repo, target_is_directory=True)
            for output in (repo, repo / "nested", alias, alias / "nested"):
                with self.subTest(output=output):
                    result = subprocess.run(
                        [sys.executable, str(SOURCE.resolve()),
                         "--input-root", str(root / "missing-input"),
                         "--output-root", str(output),
                         "--eeg-qc-manifest", str(root / "missing-manifest")],
                        capture_output=True, text=True, check=False,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("must resolve outside the repository", result.stderr)
                    self.assertNotIn("Input root must be", result.stderr)

    def test_alternate_qc_roster_rejected(self):
        ctx = dict(csv=csv, re=re, hashlib=hashlib)
        exec(compile(DEFINITIONS, str(SOURCE), "exec"), ctx)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.csv"
            path.write_text("participant_id\n" + "".join(f"NDAR{i:08d}\n" for i in range(13)))
            with self.assertRaisesRegex(ValueError, "differs from the frozen"):
                ctx["read_frozen_qc_ids"](path)


if __name__ == "__main__":
    unittest.main()
