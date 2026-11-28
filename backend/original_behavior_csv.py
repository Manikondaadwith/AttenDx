"""Read one unmodified HBN study export without retaining the full cohort."""
import csv
import hashlib
import io
import math
import re

EID = re.compile(r"NDAR[A-Z0-9]{8}")


def read_record(file, participant):
    if not EID.fullmatch(participant):
        raise ValueError("Enter the original HBN participant reference.")
    length = file.seek(0, 2)
    if not 0 < length <= 8 * 1024 * 1024:
        raise ValueError("Each original CSV must be at most 8 MB. Use a participant-scoped export when needed.")
    file.seek(0)
    digest = hashlib.file_digest(file, "sha256").hexdigest()
    file.seek(0)
    text = io.TextIOWrapper(file, encoding="utf-8-sig", newline="")
    record = None
    try:
        reader = csv.DictReader(text)
        if "EID" not in (reader.fieldnames or ()):
            raise ValueError("The original export must contain an EID column.")
        for row in reader:
            match = EID.search(row.get("EID") or "")
            if match and match.group() == participant:
                if record is not None:
                    raise ValueError("The export has multiple rows for that participant. Use a verified single-visit export.")
                record = row
    finally:
        text.detach()
    if record is None:
        raise ValueError("The participant was not found in both original exports.")
    return record, digest


def load_original_behavior(saat_file, nih_file, participant, age):
    saat, saat_hash = read_record(saat_file, participant)
    nih, nih_hash = read_record(nih_file, participant)
    behavior = {"age": age, "protocol": "HBN_ACE_SAAT", "rt_representation": "original_HBN_source"}
    for key in ("NIH7_Flanker", "NIH7_Card"):
        behavior[key] = float(nih[key])
    for condition in ("sustained", "impulsive"):
        trials = []
        for index in range(40):
            suffix = f"_{condition.title()}_trial{index}"
            outcome = saat["ACE_SAAT_trial_accuracy" + suffix].strip().lower().replace("_", " ").replace("-", " ")
            value = saat["ACE_SAAT_response_time" + suffix]
            try:
                reaction = float(value)
                reaction = reaction if math.isfinite(reaction) else None
            except (TypeError, ValueError):
                reaction = None
            trials.append({"outcome": outcome, "rt": reaction})
        behavior[condition] = trials
    return behavior, saat_hash, nih_hash
