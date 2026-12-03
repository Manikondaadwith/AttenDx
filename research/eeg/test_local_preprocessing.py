"""Synthetic tests for local EEG handoffs; never load a recording or fit a model."""

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

if __package__:
    from . import audit_release, batch_storage as storage, run_preprocessing_batch as batch
    from .local_batch_io import checked_output
else:
    import audit_release
    import batch_storage as storage
    import run_preprocessing_batch as batch
    from local_batch_io import checked_output


class LocalPreprocessingTest(unittest.TestCase):
    def test_checkpoint_audit_resume_restore_and_private_output(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("ATTENDX_SYNTHETIC_TEST_TMP")) as scratch:
            base = Path(scratch)
            raw = base / "raw"
            pid = ["ND" + "AR" + f"SYNTHETIC{i:02d}" for i in range(3)]
            for i, key in enumerate(pid):
                parent = raw / "participants" / f"sub-{key}"
                parent.mkdir(parents=True)
                if i < 2:
                    (parent / f"sub-{key}_task-RestingState_eeg.set").write_bytes(b"not a recording; synthetic test stub")
                    (parent / f"sub-{key}_task-RestingState_channels.tsv").write_text("name\tunits\n")
                else:
                    (parent / "RestingState.mat").write_bytes(b"synthetic test stub")
            cohort = base / "cohort.csv"
            pd.DataFrame({"participant_id": pid, "diagnosis": ["ADHD", "ADHD", "NoDX"]}).to_csv(cohort, index=False)
            exclusions = base / "exclusions.csv"
            reasons = {
                "SYNTH_EX01": "ADHD_missing_required_NIH7_Flanker",
                "SYNTH_EX02": "ADHD_missing_required_NIH7_Flanker",
                "SYNTH_EX03": "ADHD_missing_required_NIH7_Card",
            }
            pd.DataFrame(list(reasons.items()), columns=["participant_id", "reason"]).to_csv(exclusions, index=False)
            cfg = base / "config.json"
            cfg.write_text(json.dumps({"processing_version": storage.VERSION, "explicit_exclusions": reasons}))
            stage = base / "stage"
            settings = dict(raw_root=raw, cohort_path=cohort, exclusions_path=exclusions,
                            original_config=cfg, output=stage)
            seen = []

            def worker(row, *, file_map, stage):
                key = row.participant_id
                seen.append(key)
                target = stage / "participants" / key
                target.mkdir()
                for member in storage.REQUIRED_OUTPUTS:
                    if member == "features.json":
                        (target / member).write_text(json.dumps({
                            "participant_id": key, "diagnosis": row.diagnosis,
                            "format": file_map[key]["format"], "processing_version": storage.VERSION,
                        }))
                    elif member == "qc.json":
                        (target / member).write_text("{}")
                    elif member.endswith(".csv"):
                        (target / member).write_text("participant_id,annotation\n")
                    else:
                        (target / member).write_bytes(b"intentionally invalid synthetic NPZ; audit must flag it")
                return {"status": "PROCESSED"}, {}

            with patch.multiple(storage, EXPECTED_N=3, EXPECTED_DIAG={"ADHD": 2, "NoDX": 1},
                                EXPECTED_FORMAT={"SET": 2, "MAT": 1}, CHECKPOINT_N=2):
                self.assertEqual(batch.run_batch(**settings, inventory_only=True)["scheduled"], 3)
                self.assertFalse(stage.exists())
                result = batch.run_batch(**settings, worker=worker)
                self.assertEqual(result["packed_terminal"], 3)
                self.assertEqual(seen, pid)
                packs = sorted((stage / "chunks").glob("*.hbnpack"))
                self.assertEqual(len(packs), 2)
                with storage._open_hbnpack_zip(packs[0]) as archive:
                    manifest = json.loads(archive.read("__meta__/manifest.json"))
                    for item in manifest["files"]:
                        self.assertEqual(hashlib.sha256(archive.read(item["relative_path"])).hexdigest(),
                                         item["sha256"])
                self.assertEqual(batch.run_batch(**settings, worker=worker)["attempted"], 0)
                self.assertEqual(seen, pid)
                restored = base / "restored"
                result = batch.run_batch(**(settings | {"output": restored}), restore=stage, worker=worker)
                self.assertEqual(result["attempted"], 0)
                self.assertEqual(result["packed_terminal"], 3)

                findings = base / "audit"
                original = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in packs}
                with patch.multiple(audit_release, EXPECTED_N=3, EXPECTED_DIAGNOSIS={"ADHD": 2, "NoDX": 1},
                                    EXPECTED_FORMAT={"SET": 2, "MAT": 1}):
                    audit_release.run_audit(release=stage, raw_root=raw, exclusions=exclusions, output=findings)
                self.assertEqual(original, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in packs})
                flagged = pd.read_csv(findings / "packed_but_invalid_participants.csv")
                self.assertEqual(len(flagged), 3)
                self.assertIn("audit_issues", flagged)
                self.assertTrue((findings / "summary.json").is_file())

            checkout = base / "checkout"
            checkout.mkdir()
            (checkout / ".git").mkdir()
            (checkout / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
            alias = base / "alias"
            alias.symlink_to(checkout, target_is_directory=True)
            for destination in (checkout / "bad", alias / "bad"):
                with self.assertRaises(ValueError):
                    checked_output(destination)


if __name__ == "__main__":
    unittest.main()
