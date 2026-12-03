"""Local path contract for the documented AttenDx research source adaptation."""

import argparse
import csv
import os
import json
from pathlib import Path


def _private_path(value, relative_to, repository):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Every configured path must be a non-empty string.")
    candidate = Path(value).expanduser()
    path = (candidate if candidate.is_absolute() else relative_to / candidate).resolve()
    if path.is_relative_to(repository):
        raise ValueError("Keep private settings, inputs, and outputs outside the repository.")
    return path


def resolve_private_config(config_path, repository):
    """Validate only paths and schema; no study data are loaded here."""
    config_path = _private_path(str(config_path), Path.cwd(), repository)
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    required_files = (
        "eeg_features_csv", "frozen_split_csv", "qc_exclusions_csv",
        "historical_outer_folds_csv", "saat_csv", "nih_scores_csv", "age_metadata_tsv",
    )
    required_dirs = ("input_root", "output_root", "mri_root")
    required_caches = ("regional_cache", "deep_cache")
    required = set(required_files + required_dirs + required_caches)
    if not isinstance(raw, dict) or required - raw.keys() or raw.keys() - required - {"resume_directory"}:
        raise ValueError("Invalid path settings; use the key list in config.example.json.")
    paths = {
        key: _private_path(value, config_path.parent, repository)
        for key, value in raw.items() if value is not None
    }
    if required - paths.keys():
        raise ValueError("Required private input or output path is missing.")
    for key in required_files:
        if not paths[key].is_file():
            raise ValueError(f"{key} must refer to an existing file.")
    for key in required_dirs:
        if not paths[key].is_dir():
            raise ValueError(f"{key} must refer to an existing directory.")
    for key in required_caches:
        if not (paths[key].is_file() or paths[key].is_dir()):
            raise ValueError(f"{key} must refer to an existing ZIP or extracted directory.")
    root, output = paths["input_root"], paths["output_root"]
    for key in (*required_files, *required_caches, "mri_root"):
        if paths[key].is_relative_to(output) or output.is_relative_to(paths[key]):
            raise ValueError("Do not store any input under or around the output directory.")
    if root.is_relative_to(output) or output.is_relative_to(root):
        raise ValueError("Choose disjoint input and output roots.")
    resume = paths.get("resume_directory")
    if resume is not None and (resume == output or not resume.is_relative_to(output) or not resume.is_dir()):
        raise ValueError("Resume only an existing trusted run strictly below the configured output root.")
    return paths


def parse_config(repository, *, allow_resume=False):
    if not __debug__:
        raise RuntimeError("Assertion checks are required; do not use optimized Python.")
    parser = argparse.ArgumentParser(description="Run archived AttenDx training methods on authorized local inputs.")
    parser.add_argument("--config", required=True, help="Path to the private JSON configuration (outside Git).")
    parser.add_argument("--check-config", action="store_true", help="Validate paths only; do not load data or train.")
    cli = parser.parse_args()
    settings = resolve_private_config(cli.config, repository.resolve())
    if not allow_resume and settings.get("resume_directory") is not None:
        parser.error("The original base-only experiment cannot resume.")
    if cli.check_config:
        parser.exit(message="Private path configuration passed; no study data were read.\n")
    os.umask(0o077)
    return settings


def read_qc_exclusions(path, canonical_id):
    """Read the approved one-column roster; never print identifiers on error."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != ["participant_id"]:
            raise ValueError("QC exclusions CSV must contain only a participant_id column.")
        identifiers = [canonical_id(row["participant_id"]) for row in reader]
    if len(identifiers) != 13 or None in identifiers or len(set(identifiers)) != 13:
        raise ValueError("Expected exactly 13 valid, distinct approved EEG QC exclusions.")
    return set(identifiers)
