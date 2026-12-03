"""Private I/O guards shared by the original EEG batch and audit adapters."""

import csv
import re
from collections import Counter
from pathlib import Path


def _git_marker(path):
    marker = path / ".git"
    # A Git worktree or submodule uses a file; a normal checkout has HEAD
    # and/or a metadata directory. Some sandboxes mount empty .git placeholders.
    return marker.is_symlink() or marker.is_file() or (
        marker.is_dir() and any((marker / name).exists() or (marker / name).is_symlink()
                                for name in ("HEAD", "config", "objects", "commondir"))
    )


def checked_output(path, *, sources=()):
    output = Path(path).resolve()
    checkout_source = Path(__file__).resolve().parents[2]
    if output.is_relative_to(checkout_source) or any(_git_marker(p) for p in (output, *output.parents)):
        raise ValueError("private EEG outputs must not be in a Git checkout")
    for source in sources:
        source = Path(source).resolve()
        if output.is_relative_to(source) or source.is_relative_to(output):
            raise ValueError("EEG outputs must be separate from inputs")
    return output


def read_exclusions(path):
    """Read current access-approved copy of the original three exclusions."""
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        source = csv.DictReader(handle)
        if not {"participant_id", "reason"} <= set(source.fieldnames or ()):
            raise ValueError("exclusion CSV requires participant_id and reason")
        result = {}
        for row in source:
            pid = row["participant_id"].strip().upper()
            if not re.fullmatch(r"[A-Z0-9_-]{1,128}", pid) or pid in result:
                raise ValueError("missing, malformed, or duplicated exclusion ID")
            result[pid] = row["reason"].strip()
    if Counter(result.values()) != {
        "ADHD_missing_required_NIH7_Flanker": 2,
        "ADHD_missing_required_NIH7_Card": 1,
    }:
        raise ValueError("exclusion inventory differs from the original reason counts")
    return result


def reject_symlink_members(directory):
    """An existing private stage or imported checkpoint must not redirect writes."""
    for path in Path(directory).rglob("*"):
        if path.is_symlink() or path.name == ".git":
            raise ValueError("symlinks and nested Git checkouts inside EEG batch checkpoints are not supported")
