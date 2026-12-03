"""Synthetic end-to-end audit handoff and local pack staging (no private records)."""
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from .merge_psd_recovery import merge_recovered_release
    from .recover_from_audit import (
        MAGIC, PSD_ONLY_ISSUE, REQUIRED, VERSION, recover_from_audit,
        require_private_output, select_psd_only_candidates,
    )
else:
    from merge_psd_recovery import merge_recovered_release
    from recover_from_audit import (
        MAGIC, PSD_ONLY_ISSUE, REQUIRED, VERSION, recover_from_audit,
        require_private_output, select_psd_only_candidates,
    )


def npz(**items):
    out = io.BytesIO()
    np.savez_compressed(out, **items)
    return out.getvalue()


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def payload(pid, fmt):
    set_fmt = fmt == "SET"
    names = np.array([f"E{i+1}" for i in range(64)])
    t = np.arange(1000) / 250
    a = np.broadcast_to(np.sin(2*np.pi*10*t) * 1e-6, (1, 64, 1000))
    qc = dict(participant_id=pid, format=fmt, diagnosis="ADHD", processing_version=VERSION,
              status="PROCESSED" if set_fmt else "PROCESSED_EXPLORATORY_MAT",
              output_sampling_hz=250, notch_hz=60, final_filter_hz=[.5,45.],
              condition_summary={"EC": {"condition_usable": True}},
              regional_coverage={"frontal": 1.},
              unit_status="VERIFIED_MICROVOLTS_FROM_CHANNELS_TSV" if set_fmt else "UNKNOWN_NATIVE_UNITS_NO_CONVERSION",
              channel_mapping_status="VERIFIED_SET_CHANNELS_TSV_AND_GSN_HYDROCEL_129" if set_fmt else "UNVERIFIED_ANONYMOUS_CHANNEL_INDEX",
              reference_status="common-average reference",
              cleaning_method="MNE_PICARD_EXTENDED_INFOMAX_ICA_ICLABEL" if set_fmt else "FILTER_AND_RESIDUAL_SEGMENT_QC_ONLY_ANONYMOUS_MAT",
              spatial_features_allowed=set_fmt, absolute_power_allowed=set_fmt)
    feature = dict(participant_id=pid, format=fmt, diagnosis="ADHD", processing_version=VERSION,
                   mat_global_features_exploratory_only=not set_fmt)
    row_status = "GOOD_MEASURED" if set_fmt else "ANONYMOUS_MEASURED_NO_SPATIAL_QC"
    out = {name: b"synthetic\n" for name in REQUIRED}
    out.update({
        "epochs.npz": npz(epochs=a, conditions=np.array(["EC"]), cycles=np.array([1]),
                          offsets_s=np.array([0.]), interval_ids=np.array(["test"]), channel_names=names),
        "psd.npz": npz(freqs_hz=np.linspace(0, 125, 501), epoch_psd=np.ones((1,64,501), np.float32)),
        "qc.json": json.dumps(qc).encode(),
        "features.json": json.dumps(feature).encode(),
        "channel_qc.csv": pd.DataFrame(dict(channel=names,status=row_status,region="frontal")).to_csv(index=False).encode(),
    })
    return out


def make_pack(path, entries, corrupt_member=None):
    manifest = dict(processing_version=VERSION, participant_ids=list(entries), files=[])
    with path.open("wb") as raw:
        raw.write(MAGIC)
        with zipfile.ZipFile(raw, "w") as zf:
            for pid, files in entries.items():
                for name, blob in files.items():
                    member = f"participants/{pid}/{name}"
                    zf.writestr(member, blob, compress_type=(zipfile.ZIP_STORED if name=="psd.npz" else zipfile.ZIP_DEFLATED))
                    manifest["files"].append(dict(relative_path=member,
                                                  sha256=("0"*64 if member==corrupt_member else sha(blob)),
                                                  size_bytes=len(blob)))
            zf.writestr("__meta__/manifest.json", json.dumps(manifest))
    return sha(path.read_bytes())


class LocalPSDRecoveryTest(unittest.TestCase):
    def test_selection_original_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            audit = Path(tmp) / "audit.csv"
            possible = [f"NDAR{i:08d}" for i in range(4)]
            pd.DataFrame(dict(participant_id=possible, diagnosis="ADHD", format="SET",
                              audit_issues=[f"  {PSD_ONLY_ISSUE}; ",f"{PSD_ONLY_ISSUE};OTHER","OTHER",None])).to_csv(audit,index=False)
            self.assertEqual(select_psd_only_candidates(audit).participant_id.tolist(), possible[:1])

    def test_recovery_and_merge_preserve_archive_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            release, audit, out, stage = [root/name for name in ("release","audit","recovered","stage")]
            (release/"chunks").mkdir(parents=True)
            (release/"reports").mkdir()
            (release/"pipeline_config.json").write_text("{}")
            audit.mkdir()
            pid_a, pid_b, pid_c, pid_d = [f"NDAR{i:08d}" for i in range(4)]
            entries={pid_c: payload(pid_c,"SET"),pid_b: payload(pid_b,"MAT"),pid_a: payload(pid_a,"SET")}
            separate={pid_d: payload(pid_d,"SET")}
            source = release/"chunks"/"participants_01.hbnpack"
            source_2 = release/"chunks"/"participants_02.hbnpack"
            fingerprint = make_pack(source, entries)
            fingerprint_2 = make_pack(source_2, separate)
            pd.DataFrame(dict(participant_id=list(entries)+[pid_d], old=[4,5,6,7])).to_csv(release/"reports"/"participant_features.csv",index=False)
            pd.DataFrame(dict(participant_id=[pid_b,pid_a,pid_c],diagnosis="ADHD",format=["MAT","SET","SET"],
                              audit_issues=[PSD_ONLY_ISSUE,PSD_ONLY_ISSUE, f"{PSD_ONLY_ISSUE};OTHER"])).to_csv(audit/"packed_but_invalid_participants.csv",index=False)
            pd.DataFrame(dict(participant_id=[pid_c,pid_d], processing_status=["PROCESSED","FAILED_RETRYABLE"])).to_csv(audit/"participant_audit_592.csv",index=False)
            recovered = recover_from_audit(release,audit,out)
            self.assertEqual(recovered.participant_id.tolist(),[pid_b,pid_a])
            self.assertEqual(recovered.recovery_status.tolist(),["RECOVERED_PSD_AND_FEATURES"]*2)
            self.assertEqual(pd.read_csv(out/"reports"/"failed_retryable_for_second_pass.csv").participant_id.tolist(),[pid_d])
            preview = pd.read_csv(out/"reports"/"participant_features_recovered.csv")
            self.assertEqual(preview.participant_id.tolist(),list(entries)+[pid_d])
            self.assertEqual(preview.psd_recovery_applied.tolist(),[False,True,True,False])
            with np.load(out/"overrides"/pid_b/"psd.npz",allow_pickle=False) as z:
                self.assertEqual(z["EO_mean_psd"].shape,(0,0))
                self.assertEqual(z["EC_mean_psd"].shape,(64,501))
                self.assertEqual(float(z["freqs_hz"][np.argmax(z["EC_mean_psd"][0])]),10.)
            mat = json.loads((out/"overrides"/pid_b/"features.json").read_bytes())
            self.assertTrue(mat["mat_global_features_exploratory_only"])
            self.assertFalse(mat["absolute_power_allowed"])
            self.assertNotIn("EC_frontal_alpha_log10_uV2",mat)

            summary=merge_recovered_release(release,out,stage,"synthetic",expected_recovered=2)
            self.assertEqual(summary["recovered_participant_ids"],[pid_a,pid_b])
            self.assertEqual(summary["updated_member_count"],4)
            self.assertEqual(summary["participant_count_after_update"],4)
            self.assertEqual(sha(source.read_bytes()),fingerprint)
            self.assertEqual(sha(source_2.read_bytes()),fingerprint_2)
            merged=stage/"chunks"/source.name
            self.assertFalse(merged.is_symlink())
            self.assertTrue((stage/"chunks"/source_2.name).is_symlink())
            with zipfile.ZipFile(source) as initial, zipfile.ZipFile(merged) as final:
                self.assertIsNone(final.testzip())
                self.assertEqual(set(initial.namelist()),set(final.namelist()))
                for name in initial.namelist():
                    self.assertEqual(initial.getinfo(name).compress_type,final.getinfo(name).compress_type)
                    if name.endswith(("psd.npz","features.json")) and any(name.startswith(f"participants/{p}/") for p in (pid_a,pid_b)):
                        self.assertNotEqual(initial.read(name),final.read(name))
                    elif name!="__meta__/manifest.json":
                        self.assertEqual(initial.read(name),final.read(name))
                self.assertEqual(json.loads(final.read("__meta__/manifest.json"))["participant_ids"],list(entries))
            staged = pd.read_csv(stage/"reports"/"participant_features.csv")
            self.assertEqual(staged.participant_id.tolist(),list(entries)+[pid_d])
            self.assertEqual(staged.old.tolist(),[4,5,6,7])
            self.assertEqual(staged.at[2,"EC_frontal_alpha_relative"],1.0)
            self.assertEqual(staged.at[1,"EC_global_alpha_relative_native"],1.0)

    def test_invalid_provenance_and_source_hash_refuse_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release, audit, out = [root/name for name in ("release","audit","recovered")]
            (release/"chunks").mkdir(parents=True)
            (release/"reports").mkdir()
            audit.mkdir()
            a, b = [f"NDAR{i:08d}" for i in range(2)]
            first, second = payload(a,"SET"), payload(b,"SET")
            invalid_qc = json.loads(first["qc.json"])
            invalid_qc["notch_hz"]=50
            first["qc.json"] = json.dumps(invalid_qc).encode()
            fp = make_pack(release/"chunks"/"participants_1.hbnpack",{a:first,b:second},f"participants/{b}/qc.json")
            pd.DataFrame(dict(participant_id=[a,b])).to_csv(release/"reports"/"participant_features.csv",index=False)
            pd.DataFrame(dict(participant_id=[a,b],diagnosis="ADHD",format="SET",audit_issues=PSD_ONLY_ISSUE)).to_csv(audit/"packed_but_invalid_participants.csv",index=False)
            result = recover_from_audit(release,audit,out)
            self.assertEqual(result.recovery_status.tolist(),["NOT_RECOVERED"]*2)
            self.assertIn("Notch provenance",result.reason.iloc[0])
            self.assertIn("Manifest SHA256",result.reason.iloc[1])
            self.assertEqual(list((out/"overrides").iterdir()),[])
            self.assertEqual(sha((release/"chunks"/"participants_1.hbnpack").read_bytes()),fp)

    def test_restricted_output_cannot_resolve_into_checkout_or_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            repo=Path(__file__).resolve().parents[2]
            alias=root/"alias"
            alias.symlink_to(repo,target_is_directory=True)
            for candidate in (repo/"fresh",alias/"fresh",root/"source"/"fresh"):
                with self.subTest(candidate=candidate),self.assertRaises(ValueError):
                    require_private_output(candidate,root/"source")


if __name__ == "__main__":
    unittest.main()
