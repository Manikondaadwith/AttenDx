"""Verify pinned DeepMRIPrep runtime files. Provision only when invoked explicitly."""
import hashlib
import json
from pathlib import Path
import tempfile
import urllib.request

MANIFEST = json.loads(Path(__file__).with_name("deepmriprep-assets.json").read_text())


def blob_matches(path, size, expected):
    if not path.is_file() or path.stat().st_size != size:
        return False
    # Git hashes the length-prefixed blob stored at the pinned upstream commit.
    digest = hashlib.sha1(f"blob {size}\0".encode(), usedforsecurity=False)
    with path.open("rb") as stream:
        while data := stream.read(1024**2):
            digest.update(data)
    return digest.hexdigest() == expected


def verify_package_assets(data_path):
    invalid = [name for name, (size, expected) in MANIFEST["files"].items()
               if not blob_matches(data_path / name, size, expected)]
    if invalid:
        raise ValueError("Missing or mismatched pinned files: " + ", ".join(invalid))


def provision():
    from importlib.metadata import distribution

    dist = distribution("deepmriprep")
    if dist.version != "0.3.0":
        raise ValueError("Install DeepMRIPrep 0.3.0 before provisioning")
    data_path = Path(dist.locate_file("deepmriprep/data"))
    commit = MANIFEST["upstream_commit"]
    base = f"https://raw.githubusercontent.com/wwu-mmll/deepmriprep/{commit}/deepmriprep/data"
    for name, (size, expected) in MANIFEST["files"].items():
        dest = data_path / name
        if blob_matches(dest, size, expected):
            continue
        dest.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            staged = Path(work) / dest.name
            with urllib.request.urlopen(f"{base}/{name}", timeout=90) as source, staged.open("xb") as target:
                remaining = size + 1
                while remaining and (chunk := source.read(min(remaining, 1024**2))):
                    target.write(chunk)
                    remaining -= len(chunk)
            if not blob_matches(staged, size, expected):
                raise ValueError(f"The pinned runtime file {name} did not match.")
            staged.replace(dest)
    verify_package_assets(data_path)
    print(f"Verified {len(MANIFEST['files'])} pinned DeepMRIPrep runtime files.")


if __name__ == "__main__":
    provision()
