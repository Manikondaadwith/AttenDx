"""Verify or publish the source-only patch to the existing private Space."""
import argparse
import hashlib
import json
from pathlib import Path

from huggingface_hub import CommitOperationAdd, HfApi

SPACE = "manikondaadwith/attendx-backend"
ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "deployment/huggingface-overrides"


def release_files():
    manifest = json.loads((OVERLAY / "source-manifest.json").read_text())
    if manifest["space"] != SPACE:
        raise SystemExit("The candidate is for a different Space.")
    for target, expected in manifest["hashes"].items():
        source = ROOT / manifest["shared_files"][target] if target in manifest["shared_files"] else OVERLAY / target
        if source.suffix not in (".py", ".png") or source.resolve().parent not in (
                OVERLAY, OVERLAY / "amfn", OVERLAY / "public/assets", ROOT / "backend"):
            raise SystemExit(f"Unexpected release source: {target}")
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise SystemExit(f"Candidate checksum changed: {target}")
        if target in manifest["updated_files"]:
            yield target, source


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    manifest = json.loads((OVERLAY / "source-manifest.json").read_text())
    files = dict(release_files())
    if set(files) != set(manifest["updated_files"]):
        raise SystemExit("The candidate file list is incomplete.")
    api = HfApi()
    info = api.space_info(SPACE)
    if not info.private:
        raise SystemExit("Refusing to publish to a Space that is not private.")
    if args.verify:
        from huggingface_hub import hf_hub_download
        for target in files:
            path = Path(hf_hub_download(SPACE, target, repo_type="space", revision=info.sha))
            if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["hashes"][target]:
                raise SystemExit(f"Deployed source differs: {target}")
        print(f"Verified {len(files)} changed source files at {info.sha}")
        return
    if info.sha != manifest["base_revision"]:
        raise SystemExit(f"The Space changed from the audited revision to {info.sha}. Review before deployment.")
    if not args.apply:
        print(f"Verified {len(files)} changed source files against private Space parent {info.sha}.")
        return
    result = api.create_commit(SPACE, repo_type="space", parent_commit=info.sha,
                               operations=[CommitOperationAdd(path_in_repo=target, path_or_fileobj=source)
                                           for target, source in files.items()],
                               commit_message=manifest.get("commit_message", "Publish audited AttenDx source overlay"))
    print(result.oid)


if __name__ == "__main__":
    main()
