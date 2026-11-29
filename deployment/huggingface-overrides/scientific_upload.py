"""Stage same-recording sidecars privately and inspect in an isolated interpreter."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from fastapi import HTTPException
from model3_intake import scientific_python


def inspect_bundle(directory, primary, companions, *, staged_paths=None):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}",primary.name):
        raise HTTPException(422,"Rename the recording and sidecars using simple matching filenames.")
    if primary.suffix.lower()==".set":
        required=primary.stem.removesuffix("_eeg")+"_channels.tsv"
        allowed={required,primary.with_suffix(".fdt").name}
    else:
        stem = primary.name[:-7] if primary.name.lower().endswith(".nii.gz") else primary.stem
        required = stem + ".json"
        allowed={required}
    names=[part.filename for part in companions]
    if required not in names or len(set(names))!=len(names) or not set(names)<=allowed:
        raise HTTPException(422,"Include the matching channels.tsv and referenced FDT for EEG, or the matching acquisition JSON for MRI.")
    hashes={}
    if staged_paths is not None and len(staged_paths)!=len(companions):
        raise HTTPException(422,"Recording sidecar mismatch.")
    for index,part in enumerate(companions):
        dest=directory/part.filename
        limit=200*1024**2 if dest.suffix==".fdt" else 1024**2
        n=0
        digest=hashlib.sha256()
        if staged_paths is not None:
            source=staged_paths[index]
            if not source.is_file() or source.is_symlink() or not 0<source.stat().st_size<=limit or dest.exists():
                raise HTTPException(422,"Invalid staged recording sidecar.")
            # Source and destination are in the same job-owned temp directory.
            source.rename(dest)
            with dest.open("rb") as stream:
                while chunk:=stream.read(1024**2):digest.update(chunk)
        else:
            with dest.open("xb") as output:
                while chunk:=part.file.read(1024**2):
                    n+=len(chunk)
                    if n>limit:
                        raise HTTPException(413,"The companion file exceeds the supported size.")
                    digest.update(chunk)
                    output.write(chunk)
        hashes[part.filename]=digest.hexdigest()
    python = scientific_python()
    try:
        result=subprocess.run([python,"-m","amfn.inspect_recording",str(primary.resolve())],cwd=Path(__file__).parent,
                              env={**os.environ,"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1"},
                              capture_output=True,text=True,timeout=180)
        details=json.loads(result.stdout.splitlines()[-1])
    except (OSError,subprocess.TimeoutExpired,IndexError,ValueError) as exc:
        raise HTTPException(503,"Recording inspection is unavailable. Please retry.") from exc
    if result.returncode:
        raise HTTPException(422,details.get("error","The recording could not be verified."))
    return {**details,"sidecar_sha256":hashes,"scientific_qc":"pending"}
