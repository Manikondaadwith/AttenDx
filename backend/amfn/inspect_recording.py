"""Private worker operating only on staged files with server-controlled paths."""
import csv
import json
import re
import sys
from pathlib import Path
import numpy as np


class InvalidRecording(ValueError):
    pass


def inspect_set(path):
    from scipy.io import loadmat
    from .eeg_v8 import EXPECTED_CHANNELS, SF_RAW, events_from_raw, build_intervals
    import mne
    try:
        contents = loadmat(path, simplify_cells=True)
    except NotImplementedError as exc:
        raise InvalidRecording("Export the EEGLAB SET in a MATLAB v7.2 or earlier container with its matching sidecars.") from exc
    eeg = contents.get("EEG", contents)
    signal = eeg.get("data")
    if isinstance(signal,str):
        if signal != path.with_suffix(".fdt").name or not path.with_suffix(".fdt").is_file():
            raise InvalidRecording("Supply the matching FDT referenced by this SET.")
    elif not isinstance(signal,np.ndarray) or signal.ndim!=2 or not np.isfinite(signal).all():
        raise InvalidRecording("The SET must contain a continuous recording or a matching FDT reference.")
    del contents,eeg,signal
    stem=path.stem.removesuffix("_eeg")
    with path.with_name(stem+"_channels.tsv").open(encoding="utf-8-sig") as stream:
        channels=list(csv.DictReader(stream,delimiter="\t"))
    if [c.get("name") for c in channels]!=EXPECTED_CHANNELS:
        raise InvalidRecording("Supply channels.tsv in E1 through E128, Cz order.")
    for c in channels:
        if c.get("type","EEG").lower()!="eeg" or c.get("units","").lower().replace("μ","u").replace("µ","u").strip() not in ("uv","microvolt","microvolts"):
            raise InvalidRecording("Channel metadata must declare microvolt units for all 129 EEG channels.")
    with mne.io.read_raw_eeglab(path,preload=False,verbose="ERROR") as raw:
        if raw.ch_names!=EXPECTED_CHANNELS or abs(raw.info["sfreq"]-SF_RAW)>1e-6:
            raise InvalidRecording("Use a 129-channel HydroCel resting-state recording sampled at 500 Hz.")
        try:
            build_intervals(events_from_raw(raw, None), raw.n_times / SF_RAW)
        except ValueError as exc:
            raise InvalidRecording("Required resting-state annotations or five complete eyes-open/eyes-closed cycles could not be verified.") from exc
        for i in range(0,raw.n_times,10000):
            if not np.isfinite(raw.get_data(start=i,stop=min(i+10000,raw.n_times))).all():
                raise InvalidRecording("The recording contains invalid samples.")
        return {"channels":129,"sfreq":500,"resting_cycles":5}


def inspect_mri(path):
    import nibabel as nib
    name = path.name[:-7] if path.name.lower().endswith(".nii.gz") else path.stem
    meta=json.loads(path.with_name(name+".json").read_text())
    evidence=" ".join(str(meta.get(k,"")) for k in ("SeriesDescription","ProtocolName","BIDSsuffix","suffix"))
    evidence = evidence.replace("_", " ")
    if not re.search(r"\bT1w\b|\bT1[ -]+weighted\b|mprage", evidence, re.I):
        raise InvalidRecording("Supply acquisition metadata identifying a T1-weighted structural scan.")
    img=nib.load(path)
    if len(img.shape)!=3 or np.prod(img.shape,dtype=float)>100_000_000 or not np.isfinite(img.affine).all() or abs(np.linalg.det(img.affine[:3,:3]))<1e-8:
        raise InvalidRecording("Invalid three-dimensional MRI geometry.")
    a=img.get_fdata(dtype=np.float32,caching="unchanged")
    if not np.isfinite(a).all() or a.max()==a.min():
        raise InvalidRecording("The MRI data are empty or contain invalid voxel values.")
    result = {"shape": list(img.shape), "t1_acquisition_declared": True}
    if declared_site := meta.get("AttenDxHbnAcquisition"):
        if declared_site not in ("HBNsiteCBIC|VNavNorm", "HBNsiteRU|HCP"):
            raise InvalidRecording("The declared MRI acquisition category is unsupported.")
        result["declared_site_acquisition"] = declared_site
    return result


if __name__=="__main__":
    path=Path(sys.argv[1])
    try:
        result=inspect_set(path) if path.suffix.lower()==".set" else inspect_mri(path)
    except Exception as exc:
        # Only explicit validation messages from this worker may leave the process.
        msg=str(exc) if isinstance(exc, InvalidRecording) else "Check the scan, matching sidecars and acquisition metadata."
        print(json.dumps({"error":msg}))
        sys.exit(1)
    print(json.dumps(result))
