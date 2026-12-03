"""Recompute the original notebook's PSD-only cases from saved cleaned epochs."""

import argparse
import hashlib
import io
import json
import re
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

if __package__:
    from .recover_spectra import REGIONS, VERSION, rebuild_features
else:
    from recover_spectra import REGIONS, VERSION, rebuild_features

MAGIC = b"HBNPACK1\0"
PARTICIPANT_ID = re.compile(r"NDAR[A-Z0-9]{8}\Z")
PSD_ONLY_ISSUE = "RECOMPUTED_WELCH_PSD_DOES_NOT_MATCH_SAVED_PSD"


def require_private_output(path, *inputs):
    destination = Path(path).resolve()
    if destination.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Output must resolve outside the repository.")
    for source in map(lambda p: Path(p).resolve(), inputs):
        if destination.is_relative_to(source) or source.is_relative_to(destination):
            raise ValueError("Output must not overlap a read-only input root.")
    if Path(path).is_symlink() or destination.exists():
        raise FileExistsError("Choose a fresh output directory outside the input roots.")
    return destination


def select_psd_only_candidates(audit_csv):
    rows = pd.read_csv(audit_csv, dtype={"participant_id": str})
    if not {"participant_id", "format", "diagnosis", "audit_issues"} <= set(rows.columns):
        raise ValueError("Input does not have the original packed-invalid audit schema.")
    rows = rows.loc[rows.audit_issues.map(issues).map(lambda values: values == [PSD_ONLY_ISSUE])].copy()
    if rows.empty:
        raise RuntimeError("No PSD-only candidates found; nothing to repair.")
    ids = rows.participant_id.astype(str).str.strip().str.upper()
    if ids.duplicated().any() or not ids.map(lambda value: PARTICIPANT_ID.fullmatch(value) is not None).all():
        raise ValueError("Selected audit cases must have unique valid HBN participant identifiers.")
    return rows


REQUIRED = [
    "epochs.npz", "psd.npz", "features.json", "qc.json", "events.csv",
    "interval_qc.csv", "segment_qc.csv", "channel_qc.csv", "ica_components.csv"
]

def issues(v):
    return [] if pd.isna(v) else [x.strip() for x in str(v).split(";") if x.strip()]


def open_pack(path):
    f = open(path, "rb")
    if f.read(len(MAGIC)) != MAGIC:
        f.close()
        raise ValueError(f"Invalid HBNPACK: {path.name}")
    f.seek(len(MAGIC))
    return f, zipfile.ZipFile(f, "r")


def member_hash(zf, name):
    h = hashlib.sha256()
    with zf.open(name) as f:
        for b in iter(lambda: f.read(8*1024*1024), b""):
            h.update(b)
    return h.hexdigest()



def save_npz(path, **arrays):
    b = io.BytesIO()
    np.savez_compressed(b, **arrays)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b.getvalue())


def safe_json(obj):
    if isinstance(obj,dict): return {str(k):safe_json(v) for k,v in obj.items()}
    if isinstance(obj,(list,tuple)): return [safe_json(v) for v in obj]
    if isinstance(obj,(np.integer,)): return int(obj)
    if isinstance(obj,(np.floating,)): return float(obj) if np.isfinite(obj) else None
    if isinstance(obj,(np.bool_,)): return bool(obj)
    if isinstance(obj,float) and not np.isfinite(obj): return None
    return obj


def recover_from_audit(release_root, audit_dir, output_root):
    """Write restricted recovery artifacts under a new private directory."""
    ROOT = Path(release_root).resolve(strict=True)
    AUDIT = Path(audit_dir).resolve(strict=True)
    OUT = require_private_output(output_root, ROOT, AUDIT)
    bad = select_psd_only_candidates(AUDIT / "packed_but_invalid_participants.csv")
    OVR, REP = OUT / "overrides", OUT / "reports"
    OUT.mkdir(parents=True, exist_ok=False)
    for output in (OVR, REP):
        output.mkdir()
    # Index participant -> source pack + manifest metadata.
    index = {}
    for pack in sorted((ROOT / "chunks").glob("participants_*.hbnpack")):
        fh, zf = open_pack(pack)
        try:
            m = json.loads(zf.read("__meta__/manifest.json"))
            by_pid = defaultdict(dict)
            for item in m.get("files", []):
                parts = Path(item["relative_path"]).parts
                if len(parts) >= 3 and parts[0] == "participants":
                    by_pid[parts[1]][Path(*parts[2:]).name] = item
            for pid in m.get("participant_ids", []):
                if pid in index:
                    raise RuntimeError(f"Duplicate packed participant: {pid}")
                index[pid] = (pack, by_pid.get(pid, {}), m.get("processing_version"))
        finally:
            zf.close()
            fh.close()

    # Process only candidates with the single known PSD mismatch.
    results, replacements = [], {}

    for n,row in enumerate(bad.itertuples(index=False),1):
        pid = str(row.participant_id).strip().upper()
        fmt = str(row.format).strip().upper()
        diagnosis = str(row.diagnosis).strip()
        result = {
            "participant_id":pid, "diagnosis":diagnosis, "format":fmt,
            "recovery_status":"NOT_RECOVERED", "reason":""
        }

        try:
            if pid not in index:
                raise FileNotFoundError("Participant pack not found.")

            pack, specs, pack_ver = index[pid]
            result["source_pack"] = pack.name

            if pack_ver != VERSION:
                raise ValueError("Pack version does not match V8.")

            missing = set(REQUIRED)-set(specs)
            if missing:
                raise ValueError(f"Required pack members missing: {sorted(missing)}")

            fh,zf = open_pack(pack)
            try:
                # Verify the complete nine-file participant payload.
                for name in REQUIRED:
                    rel = f"participants/{pid}/{name}"
                    want = str(specs[name].get("sha256","")).lower()
                    if not want or member_hash(zf,rel) != want:
                        raise ValueError(f"Manifest SHA256 failed: {name}")

                qc = json.loads(zf.read(f"participants/{pid}/qc.json"))
                oldfeat = json.loads(zf.read(f"participants/{pid}/features.json"))
                chq = pd.read_csv(io.BytesIO(zf.read(f"participants/{pid}/channel_qc.csv")))

                for label,obj in (("qc",qc),("features",oldfeat)):
                    if obj.get("participant_id") != pid: raise ValueError(f"{label} ID mismatch")
                    if obj.get("processing_version") != VERSION: raise ValueError(f"{label} version mismatch")
                    if str(obj.get("diagnosis",diagnosis)) != diagnosis: raise ValueError(f"{label} diagnosis mismatch")
                    if str(obj.get("format",fmt)).upper() != fmt: raise ValueError(f"{label} format mismatch")

                if qc.get("status") not in {
                    "PROCESSED","PROCESSED_WITH_QC_GAPS",
                    "PROCESSED_NO_VALID_INTERVALS","PROCESSED_EXPLORATORY_MAT"
                }:
                    raise ValueError(f"QC status is not terminal: {qc.get('status')}")

                if float(qc.get("output_sampling_hz",-1)) != 250.0:
                    raise ValueError("Output rate metadata is not 250 Hz")
                if qc.get("final_filter_hz") != [0.5,45.0]:
                    raise ValueError("Filter provenance is not 0.5–45 Hz")
                if float(qc.get("notch_hz",-1)) != 60.0:
                    raise ValueError("Notch provenance is not 60 Hz")

                if fmt == "SET":
                    if qc.get("unit_status") != "VERIFIED_MICROVOLTS_FROM_CHANNELS_TSV":
                        raise ValueError("SET unit provenance failed")
                    if qc.get("channel_mapping_status") != "VERIFIED_SET_CHANNELS_TSV_AND_GSN_HYDROCEL_129":
                        raise ValueError("SET channel mapping provenance failed")
                    if "common-average reference" not in str(qc.get("reference_status","")).lower():
                        raise ValueError("SET average-reference provenance missing")
                    if qc.get("cleaning_method") != "MNE_PICARD_EXTENDED_INFOMAX_ICA_ICLABEL":
                        raise ValueError("SET cleaning method mismatch")

                elif fmt == "MAT":
                    if qc.get("unit_status") != "UNKNOWN_NATIVE_UNITS_NO_CONVERSION":
                        raise ValueError("MAT unit provenance failed")
                    if qc.get("channel_mapping_status") != "UNVERIFIED_ANONYMOUS_CHANNEL_INDEX":
                        raise ValueError("MAT channel mapping provenance failed")
                    if qc.get("cleaning_method") != "FILTER_AND_RESIDUAL_SEGMENT_QC_ONLY_ANONYMOUS_MAT":
                        raise ValueError("MAT cleaning method mismatch")
                    if qc.get("spatial_features_allowed") is not False or qc.get("absolute_power_allowed") is not False:
                        raise ValueError("MAT spatial/absolute power safeguards failed")
                    if oldfeat.get("mat_global_features_exploratory_only") is not True:
                        raise ValueError("MAT features not labelled exploratory")
                else:
                    raise ValueError(f"Unknown format: {fmt}")

                epz = np.load(io.BytesIO(zf.read(f"participants/{pid}/epochs.npz")),allow_pickle=False)
                oldpsd = np.load(io.BytesIO(zf.read(f"participants/{pid}/psd.npz")),allow_pickle=False)

                try:
                    if not {"epochs","conditions","cycles","offsets_s","interval_ids","channel_names"}.issubset(epz.files):
                        raise ValueError("epochs.npz keys incomplete")

                    ep = np.asarray(epz["epochs"])
                    ch = np.asarray(epz["channel_names"]).astype(str)

                    if ep.ndim != 3 or ep.shape[-1] != 1000 or ep.shape[1] != len(ch):
                        raise ValueError(f"Epoch tensor invalid: {ep.shape}")
                    if not np.isfinite(ep).all() or len(ep)==0:
                        raise ValueError("No finite accepted epochs")
                    if fmt=="SET" and not 64 <= len(ch) <= 128:
                        raise ValueError("SET channel count outside 64..128")
                    if fmt=="MAT" and not 64 <= len(ch) <= 129:
                        raise ValueError("MAT channel count outside 64..129")

                    if chq.empty or not {"channel","status"}.issubset(chq.columns):
                        raise ValueError("Channel QC table invalid")

                    if fmt=="SET":
                        good = chq[chq.status.astype(str)=="GOOD_MEASURED"].channel.astype(str)
                        if set(good) != set(ch):
                            raise ValueError("SET good channels do not match epochs")
                    else:
                        kept = chq[chq.status.astype(str)=="ANONYMOUS_MEASURED_NO_SPATIAL_QC"].channel.astype(str)
                        if set(kept) != set(ch):
                            raise ValueError("MAT retained rows do not match epochs")

                    if not {"freqs_hz","epoch_psd"}.issubset(oldpsd.files):
                        raise ValueError("Old PSD arrays missing")

                    old_p = np.asarray(oldpsd["epoch_psd"])
                    if old_p.shape != (len(ep),len(ch),501) or not np.isfinite(old_p).all() or (old_p<0).any():
                        raise ValueError("Old PSD is corrupt or has unexpected shape")

                    new_psd,newfeat,usable,paired = rebuild_features(
                        pid,fmt,epz,qc,oldfeat,chq
                    )

                    dest = OVR / pid
                    save_npz(dest/"psd.npz",**new_psd)
                    (dest/"features.json").write_text(
                        json.dumps(safe_json(newfeat),indent=2,allow_nan=False)
                    )
                    (dest/"recovery.json").write_text(json.dumps({
                        "participant_id":pid,"format":fmt,"diagnosis":diagnosis,
                        "processing_version":VERSION,
                        "recovery_method":"Recompute PSD and all PSD-derived features from saved cleaned epochs",
                        "original_epochs_modified":False,
                        "source_pack":pack.name,
                    },indent=2))

                    cov = qc.get("regional_coverage",{})
                    strict_set = bool(
                        fmt=="SET" and usable["EO"] and usable["EC"] and paired
                        and all(float(cov.get(r,0)) >= .70 for r in REGIONS)
                    )
                    mat_exploratory = bool(
                        fmt=="MAT" and usable["EO"] and usable["EC"] and paired
                    )

                    result.update({
                        "recovery_status":"RECOVERED_PSD_AND_FEATURES",
                        "reason":"All source-pack hashes and non-PSD QC passed; PSD/features regenerated from cleaned epochs.",
                        "n_epochs":int(len(ep)),
                        "n_channels":int(len(ch)),
                        "EO_usable":usable["EO"],"EC_usable":usable["EC"],
                        "paired_reactivity_usable":paired,
                        "strict_SET_training_candidate":strict_set,
                        "MAT_exploratory_candidate":mat_exploratory,
                        "override_directory":str(dest),
                    })
                    replacements[pid]=newfeat

                finally:
                    epz.close()
                    oldpsd.close()

            finally:
                zf.close()
                fh.close()

        except Exception as e:
            result["reason"] = f"{type(e).__name__}: {e}"

        results.append(result)
        if n%10==0 or n==len(bad):
            print(f"Recovery {n}/{len(bad)}",flush=True)


    res = pd.DataFrame(results)
    res.to_csv(REP/"psd_recovery_results.csv",index=False)

    # Build corrected feature table: other records stay as they were.
    features_path = ROOT/"reports"/"participant_features.csv"
    if not features_path.is_file():
        raise FileNotFoundError("Published participant_features.csv missing.")

    full = pd.read_csv(features_path,low_memory=False)
    full["participant_id"] = full["participant_id"].astype(str).str.upper()

    # Preallocate new columns in the notebook's first-seen order without
    # altering existing column order or numeric serialization.
    new_columns = dict.fromkeys(k for feat in replacements.values() for k in feat if k not in full.columns)
    if new_columns:
        full = pd.concat([full, pd.DataFrame(np.nan, index=full.index, columns=list(new_columns))], axis=1)

    for pid,feat in replacements.items():
        ix = full.index[full.participant_id==pid].tolist()
        if len(ix)!=1:
            raise ValueError(f"{pid}: expected one feature row, found {len(ix)}")
        for k,v in feat.items():
            if isinstance(v, (list, dict, tuple, str, bool, np.bool_)):
                full[k]=full[k].astype(object)
            full.at[ix[0],k] = v

    full["psd_recovery_applied"] = full.participant_id.isin(replacements)
    full.to_csv(REP/"participant_features_recovered.csv",index=False)

    # Preserve the true failed/no-pack group for a separate recovery pass.
    audit_all = AUDIT/"participant_audit_592.csv"
    if audit_all.is_file():
        a = pd.read_csv(audit_all,dtype={"participant_id":str})
        failed15 = a[a.processing_status.astype(str)=="FAILED_RETRYABLE"].copy()
        failed15.to_csv(REP/"failed_retryable_for_second_pass.csv",index=False)
    else:
        failed15 = pd.DataFrame()

    ok = res[res.recovery_status=="RECOVERED_PSD_AND_FEATURES"]
    print("\n================ RECOVERY SUMMARY ================")
    print("PSD-only candidates:",len(bad))
    print("Recovered:",len(ok))
    print("SET recovered:",int((ok["format"]=="SET").sum()))
    print("MAT recovered (exploratory only):",int((ok["format"]=="MAT").sum()))
    print("Not recovered / manual review:",len(res)-len(ok))
    print("Strict SET candidates among recovered:",int(ok.get("strict_SET_training_candidate",pd.Series(dtype=bool)).fillna(False).sum()))
    print("MAT exploratory candidates among recovered:",int(ok.get("MAT_exploratory_candidate",pd.Series(dtype=bool)).fillna(False).sum()))
    print("Separate FAILED_RETRYABLE participants:",len(failed15))
    print("Corrected feature table:",REP/"participant_features_recovered.csv")
    print("Corrected PSD/features overrides:",OVR)
    print("Recovery results:",REP/"psd_recovery_results.csv")
    print("Original input dataset was not modified.")

    return res


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-root", required=True, type=Path)
    parser.add_argument("--audit-dir", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    args = parser.parse_args()
    result = recover_from_audit(args.release_root, args.audit_dir, args.output_root)
    if not result.recovery_status.eq("RECOVERED_PSD_AND_FEATURES").all():
        parser.exit(1, "Some selected cases require manual review; see the private results CSV.\n")


if __name__ == "__main__":
    main()
