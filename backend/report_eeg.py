"""Presentation metadata derived from the persisted EEG report artifact."""
import math
from statistics import fmean

TOTAL_POWER_HZ = (1, 30)
SUMMARY_METHOD = "mean_electrode_relative_power"


def valid_power(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def condition_summary(values, bands):
    """Give each electrode with a usable denominator equal weight within a band."""
    summary = {}
    for band in bands:
        fractions = [data["relative"][band] for data in values.values()
                     if valid_power(data.get("relative", {}).get(band))]
        summary[band] = {"relative": fmean(fractions) if fractions else None, "electrodes": len(fractions)}
    return summary


def eeg_payload(artifact):
    """Expose band measurements and geometry. Spectra use the existing separate contract."""
    bands = artifact["bands"]
    conditions = {}
    summaries = {}
    status = {sensor["id"]: sensor["status"] for sensor in artifact["sensors"]}
    for condition, electrodes in artifact["conditions"].items():
        values = {}
        for name, data in electrodes.items():
            if status.get(name) in ("excluded", "reference"):
                continue
            relative = {band: value for band in bands if valid_power(value := data.get("relative", {}).get(band))}
            absolute = {band: value for band in bands if valid_power(value := data.get("power", {}).get(band))}
            if relative:
                values[name] = {"relative": relative, "absolute": absolute}
        if values:
            conditions[condition] = values
            summaries[condition] = condition_summary(values, bands)
    return {"bands": bands, "sensors": artifact["sensors"], "conditions": conditions,
            "summary": summaries, "totalPowerHz": TOTAL_POWER_HZ, "summaryMethod": SUMMARY_METHOD}


def eeg_pattern_groups(feature_names):
    """Withhold absolute and relative encodings of a regional band together."""
    groups = {}
    posterior = {
        "posterior_EC_alpha_log10_uV2": "Posterior alpha power",
        "posterior_EC_IAF_hz": "Alpha peak frequency",
        "posterior_EC_IAF_peak_height": "Alpha peak height",
        "posterior_EC_aperiodic_exponent": "Posterior spectral slope",
        "posterior_EC_aperiodic_offset": "Posterior spectral offset",
    }
    for index, name in enumerate(feature_names):
        if name in posterior:
            label = posterior[name]
        elif name.startswith("EC_"):
            _, region, band, _ = name.split("_", 3)
            label = f"{region.capitalize()} {band} activity"
        else:
            raise ValueError("Unrecognized EEG input feature")
        groups.setdefault(label, []).append(index)
    return groups
