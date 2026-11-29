# Extracted SET-only V8 scientific core. Not executed or parity-tested here.
import hashlib, time, gc
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
import mne
from scipy.signal import welch
from pyprep import NoisyChannels
from mne.preprocessing import ICA
from mne_icalabel import label_components
from fooof import FOOOF
HAVE_FOOOF = True
VERSION = "HBN_EEG_PYTHON_V8_0_2026-11-17"

SF_RAW = 500.0

SF_OUT = 250.0

LINE_HZ = 60.0

FINAL_LO, FINAL_HI = 0.5, 45.0

ICA_LO, ICA_HI, ICA_DECIM = 1.0, 100.0, 2

ICA_THRESHOLD = 0.80

SEED = 20261117

MIN_ICA_CHANNELS = 64

MIN_REGION_COVERAGE = 0.70

MIN_VALID_INTERVALS = 3

MIN_CLEAN_SECONDS_PER_CONDITION = 42.0

EXPECTED_CHANNELS = [f"E{i}" for i in range(1, 129)] + ["Cz"]

SCALP_CHANNELS = EXPECTED_CHANNELS[:-1]

REGION_COUNTS = {
    "frontal": 30, "central": 33, "temporal": 8,
    "parietal": 37, "occipital": 20
}

BANDS = {
    "delta": (1.0, 4.0),
    "theta": (4.0, 8.0),
    "alpha": (8.0, 13.0),
    "beta": (13.0, 30.0),
}

ARTIFACT_LABELS = {
    "eye blink", "muscle artifact", "heart beat", "line noise", "channel noise"
}

MONTAGE = mne.channels.make_standard_montage("GSN-HydroCel-129")

POSITIONS = MONTAGE.get_positions()["ch_pos"]

def assign_region(ch):
    x, y, z = np.asarray(POSITIONS[ch], dtype=float)
    if abs(x) >= 0.07 and -0.02 <= y <= 0.02:
        return "temporal"
    if y >= 0.05:
        return "frontal"
    if y >= -0.02:
        return "central"
    if y >= -0.07:
        return "parietal"
    return "occipital"

REGION = {ch: assign_region(ch) for ch in SCALP_CHANNELS}

actual_region_counts = {r: sum(v == r for v in REGION.values()) for r in REGION_COUNTS}

if actual_region_counts != REGION_COUNTS:
    raise RuntimeError("HydroCel region mismatch")

def sha256_file(path, chunk_size=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sidecar_path(set_path):
    stem = set_path.stem[:-4] if set_path.stem.endswith("_eeg") else set_path.stem
    return set_path.parent / f"{stem}_channels.tsv"


def load_set(pid, path, *, verified_hashes=None):
    raw = mne.io.read_raw_eeglab(str(path), preload=True, verbose="ERROR")
    if abs(float(raw.info["sfreq"]) - SF_RAW) > 1e-6 or raw.ch_names != EXPECTED_CHANNELS:
        raise ValueError("SET channel order or sampling rate differs from verified 129-channel/500-Hz structure")
    side = sidecar_path(path)
    if not side.exists():
        raise FileNotFoundError(f"SET channels.tsv missing: {side}")
    ch = pd.read_csv(side, sep="\t", dtype=str)
    if "name" not in ch.columns or ch["name"].astype(str).tolist() != EXPECTED_CHANNELS:
        raise ValueError("SET channels.tsv names/order do not match E1-E128+Cz")
    if "units" not in ch.columns:
        raise ValueError("SET channels.tsv has no units column")
    units = (ch["units"].fillna("").astype(str).str.lower()
             .str.replace("µ", "u", regex=False).str.replace("μ", "u", regex=False).str.strip())
    eegmask = ch["type"].fillna("").astype(str).str.lower().eq("eeg") if "type" in ch else pd.Series(True, index=ch.index)
    declared = units[eegmask].tolist()
    if len(declared) != 129 or not all(u in {"uv", "microvolt", "microvolts"} for u in declared):
        raise ValueError(f"SET physical units not explicitly verified as microvolts: {set(declared)}")
    for start in range(0, raw.n_times, 10000):
        if not np.isfinite(raw.get_data(start=start, stop=min(raw.n_times, start + 10000))).all():
            raise ValueError("SET raw data contain non-finite samples")
    # Cz is excluded from active scalp processing in every SET file. Its
    # per-recording constancy is recorded, not used as a hard failure gate.
    # This avoids losing an otherwise readable recording for minor residual
    # values on the online-reference channel.
    cz_index = raw.ch_names.index("Cz")
    cz_ptp_volts = float(np.ptp(raw.get_data(picks=[cz_index])))
    raw.set_montage(MONTAGE, match_case=False, on_missing="raise", verbose="ERROR")
    fdt = path.with_suffix(".fdt")
    hashes = verified_hashes or {}
    meta = {
        "format": "SET", "source_path": str(path),
        "source_sha256": hashes.get(path.name) or sha256_file(path),
        "fdt_path": str(fdt) if fdt.exists() else "",
        "fdt_sha256": (hashes.get(fdt.name) or sha256_file(fdt)) if fdt.exists() else "",
        "unit_status": "VERIFIED_MICROVOLTS_FROM_CHANNELS_TSV",
        "channel_mapping_status": "VERIFIED_SET_CHANNELS_TSV_AND_GSN_HYDROCEL_129",
        "reference_status": "Cz channel excluded from active array; common-average reference on good measured scalp channels",
        "cz_peak_to_peak_volts": cz_ptp_volts,
        "cz_constant_within_1e-10V": bool(cz_ptp_volts <= 1e-10),
        "raw_ch_names": list(raw.ch_names),
    }
    return raw, meta, None


def event_kind(e):
    code = str(e.get("raw_code", "")).strip().lower()
    desc = str(e.get("description", "")).strip().lower()
    desc_norm = desc.replace("_", "").replace("-", "").replace(" ", "")
    if code == "20" or "instructedtoopeneyes" in desc_norm or "openeyes" in desc_norm:
        return "EO"
    if code == "30" or "instructedtocloseeyes" in desc_norm or "closeeyes" in desc_norm:
        return "EC"
    if "breakcnt" in desc_norm or "boundary" in desc_norm:
        return "BOUNDARY"
    return "OTHER"


def events_from_raw(raw, mat_events):
    if mat_events is not None:
        return list(mat_events)
    out = []
    for onset, desc in zip(raw.annotations.onset, raw.annotations.description):
        d = str(desc).strip()
        lo = d.lower().replace("_", " ").replace("-", " ")
        if d == "20" or "openeyes" in d.lower() or "open eyes" in lo:
            code = "20"
        elif d == "30" or "closeeyes" in d.lower() or "close eyes" in lo:
            code = "30"
        elif "break cnt" in lo or "boundary" in lo:
            code = "boundary"
        else:
            code = d
        out.append({"onset_s": float(onset), "description": d, "raw_code": code,
                    "sample_1based": np.nan, "event_semantics_status": "SET_SOURCE_ANNOTATION"})
    return sorted(out, key=lambda z: z["onset_s"])


def build_intervals(events, duration_s):
    # Pair the chronological instruction stream, not separately sorted EO/EC
    # lists. A final unpaired EO is allowed by the observed five-complete-cycle
    # HBN recordings; any other broken alternation is rejected for review.
    relevant = [e for e in sorted(events, key=lambda z: z["onset_s"])
                if event_kind(e) in {"EO", "EC"}]
    if sum(event_kind(e) == "EO" for e in relevant) < 5 or sum(event_kind(e) == "EC" for e in relevant) < 5:
        raise ValueError("Need at least five EO and five EC markers")
    pairs = []
    pending_eo = None
    previous_ec = None
    for e in relevant:
        k = event_kind(e)
        if k == "EO":
            if pending_eo is not None:
                raise ValueError("Two EO markers occurred before an EC marker")
            if previous_ec is not None:
                inter_cycle_gap = float(e["onset_s"] - previous_ec["onset_s"])
                if not 35.0 <= inter_cycle_gap <= 45.0:
                    raise ValueError(
                        f"EC-to-next-EO marker spacing outside 35-45 seconds: {inter_cycle_gap:.3f}"
                    )
                previous_ec = None
            pending_eo = e
        elif k == "EC":
            if pending_eo is None:
                raise ValueError("EC marker occurred without a preceding EO marker")
            gap = float(e["onset_s"] - pending_eo["onset_s"])
            if not 15.0 <= gap <= 25.0:
                raise ValueError(f"EO-to-EC marker spacing outside 15-25 seconds: {gap:.3f}")
            pairs.append((pending_eo, e))
            pending_eo = None
            previous_ec = e
    # The observed protocol files contain five complete EO/EC cycles and may
    # finish with an incomplete sixth EO. Keep five complete pairs only.
    if len(pairs) < 5:
        raise ValueError(f"Only {len(pairs)} complete EO/EC cycles found")
    if len(pairs) > 5:
        raise ValueError(f"Found {len(pairs)} complete cycles; expected five; inspect event protocol")

    boundaries = [e["onset_s"] for e in events if event_kind(e) == "BOUNDARY"]
    out = []
    for cycle, (eo, ec) in enumerate(pairs, start=1):
        for cond, marker, start, stop in [
            ("EO", eo["onset_s"], eo["onset_s"] + 5.0, eo["onset_s"] + 19.0),
            ("EC", ec["onset_s"], ec["onset_s"] + 15.0, ec["onset_s"] + 29.0),
        ]:
            reason = ""
            if start < 0 or stop > duration_s:
                reason = "INTERVAL_OUTSIDE_RECORDING"
            elif any(start <= b <= stop for b in boundaries):
                reason = "CROSSES_BREAK_OR_RECORDING_BOUNDARY"
            out.append({
                "cycle": cycle, "condition": cond,
                "instruction_onset_s": float(marker),
                "start_s": float(start), "stop_s": float(stop),
                "duration_s": 14.0, "precheck_reason": reason,
            })
    return out


def robust_mad(x):
    x = np.asarray(x, dtype=float)
    med = np.nanmedian(x)
    return float(1.4826 * np.nanmedian(np.abs(x - med)))


def longest_equal_run(x):
    if len(x) < 2:
        return int(len(x))
    change = np.flatnonzero(np.diff(x) != 0)
    edges = np.r_[0, change + 1, len(x)]
    return int(np.max(np.diff(edges))) if len(edges) > 1 else int(len(x))


def full_recording_qc(raw, fmt):
    sf = float(raw.info["sfreq"])
    nper = min(4096, raw.n_times)
    nov = nper // 2
    ptp, abs95, channel_mads, dx_mads, spectra = [], [], [], [], []
    repeated_extreme, plateau_max = [], []
    # Welch uses independent channels. Preserve the same sample ordering and
    # arithmetic while avoiding a recording-wide stack of sliding FFT windows.
    for index in range(len(raw.ch_names)):
        c = raw.get_data(picks=[index])[0]
        if not np.isfinite(c).all():
            raise ValueError("Raw recording contains NaN/Inf")
        ptp.append(np.ptp(c))
        abs95.append(np.percentile(np.abs(c - np.median(c)), 95))
        channel_mads.append(robust_mad(c))
        dx_mads.append(robust_mad(np.diff(c)))
        f, power = welch(c, fs=sf, nperseg=nper, noverlap=nov, scaling="density")
        spectra.append(power)
        lo, hi = np.min(c), np.max(c)
        repeated_extreme.append(int(max(np.sum(c == lo), np.sum(c == hi))))
        plateau_max.append(longest_equal_run(c))
    ptp = np.asarray(ptp)
    p = np.stack(spectra)

    def ratio(lo, hi):
        num = (f >= lo) & (f <= hi)
        den = (f >= 1.0) & (f <= 45.0)
        if num.sum() < 2 or den.sum() < 2:
            return np.nan
        pn = np.trapezoid(p[:, num], f[num], axis=1)
        pdn = np.trapezoid(p[:, den], f[den], axis=1)
        return float(np.nanmedian(pn / np.maximum(pdn, 1e-30)))
    return {
        "finite_fraction": 1.0,
        "duration_s": float(raw.n_times / sf),
        "n_channels": len(raw.ch_names), "n_samples": raw.n_times, "sampling_hz": sf,
        "channel_ptp_median_native": float(np.median(ptp)),
        "channel_ptp_p95_native": float(np.percentile(ptp, 95)),
        "channel_abs_deviation_p95_median_native": float(np.median(abs95)),
        "channel_mad_median_native": float(np.median(channel_mads)),
        "flat_channels_full_recording": int(np.sum(ptp == 0)),
        "largest_repeated_extreme_count": int(max(repeated_extreme) if repeated_extreme else 0),
        "longest_exact_constant_plateau_samples": int(max(plateau_max) if plateau_max else 0),
        "median_first_difference_mad_native": float(np.median(dx_mads)),
        "line_noise_57_63_relative_power": ratio(57.0, 63.0),
        "slow_drift_0p5_1_relative_power": ratio(0.5, 1.0),
        "format": fmt,
        "amplitude_based_participant_rejection": False,
    }


def detect_set_bad_channels(raw):
    full_flat = [ch for ch in raw.ch_names if np.ptp(raw.get_data(picks=[ch])) == 0]
    raw.info["bads"] = sorted(set(full_flat))
    nc = NoisyChannels(
        raw, random_state=SEED, ransac=False, correlation=True,
        bad_by_manual=full_flat, average_reference=True
    )
    nc.find_all_bads(ransac=False)
    try:
        bad_dict = nc.get_bads(as_dict=True)
    except TypeError:
        bad_dict = {"combined": nc.get_bads()}
    reasons = defaultdict(list)
    if isinstance(bad_dict, dict):
        for method, vals in bad_dict.items():
            if isinstance(vals, (list, tuple, set, np.ndarray)):
                for ch in vals:
                    reasons[str(ch)].append(str(method))
            elif vals is not None:
                reasons[str(vals)].append(str(method))
    bad = sorted(set(reasons) | set(full_flat))
    good = [ch for ch in raw.ch_names if ch not in set(bad)]
    if len(good) < MIN_ICA_CHANNELS:
        raise ValueError(f"Only {len(good)} good measured scalp channels remain; need {MIN_ICA_CHANNELS}")
    channel_rows = []
    for ch in raw.ch_names:
        channel_rows.append({
            "channel": ch, "region": REGION.get(ch, "UNKNOWN"),
            "status": "BAD_OR_REMOVED" if ch in bad else "GOOD_MEASURED",
            "bad_methods": "|".join(reasons.get(ch, [])),
            "full_recording_constant": ch in full_flat,
        })
    return bad, good, dict(reasons), channel_rows


def clean_set(raw, *, timings=None):
    # Cz is the constant online reference in the audited SET recordings.
    if "Cz" not in raw.ch_names:
        raise ValueError("SET Cz reference channel missing")
    start = time.perf_counter()
    scalp = raw.copy().drop_channels(["Cz"])
    bad, good, bad_reasons, channel_rows = detect_set_bad_channels(scalp)
    good_raw = scalp.drop_channels(bad)
    if timings is not None:
        timings["bad_channel_detection"] = time.perf_counter() - start
    start = time.perf_counter()

    # ICLabel's intended input: common-average referenced, 1-100 Hz,
    # extended-Infomax decomposition. Fit on decimated data; apply to the
    # separately filtered 0.5-45 Hz analysis stream with identical channels/ref.
    fit = good_raw.copy()
    fit.notch_filter(freqs=[LINE_HZ], notch_widths=6.0, picks="eeg", verbose="ERROR")
    fit.filter(l_freq=ICA_LO, h_freq=ICA_HI, picks="eeg", method="fir", phase="zero", verbose="ERROR")
    fit.set_eeg_reference(ref_channels="average", projection=False, verbose="ERROR")

    ica = ICA(
        n_components=0.99, method="picard",
        fit_params={"ortho": False, "extended": True},
        max_iter=500, random_state=SEED
    )
    t_ica = time.perf_counter()
    if timings is not None:
        timings["ica_input_filters"] = t_ica - start
    ica.fit(fit, picks="eeg", decim=ICA_DECIM,
            reject_by_annotation=False, verbose="ERROR")
    ica_seconds = time.perf_counter() - t_ica

    start = time.perf_counter()
    pred = label_components(fit, ica, method="iclabel")
    if timings is not None:
        timings["ica_fit"] = ica_seconds
        timings["iclabel"] = time.perf_counter() - start
    start = time.perf_counter()
    labels = [str(x).lower().replace("_", " ").replace("-", " ").strip() for x in pred["labels"]]
    probs = np.asarray(pred["y_pred_proba"], dtype=float)
    if probs.ndim == 1 and len(probs) == len(labels):
        confidence = probs
    elif probs.ndim == 2 and probs.shape[0] == len(labels):
        confidence = probs.max(axis=1)
    elif probs.ndim == 2 and probs.shape[1] == len(labels):
        confidence = probs.max(axis=0)
    else:
        raise ValueError(f"ICLabel returned unexpected probability shape: {probs.shape}")

    excluded = [i for i, (lab, prob) in enumerate(zip(labels, confidence))
                if lab in ARTIFACT_LABELS and float(prob) >= ICA_THRESHOLD]
    component_rows = [{
        "component": i, "label": lab, "top_class_probability": float(confidence[i]),
        "excluded": i in excluded, "exclusion_threshold": ICA_THRESHOLD
    } for i, lab in enumerate(labels)]

    fit.close()
    del fit
    clean = good_raw
    # Final 0.5-45 Hz spectrum has no 60-Hz line band; the 60-Hz notch is
    # explicitly applied on the ICA fitting branch, while the analysis branch
    # is band-limited below 60 Hz.
    clean.filter(l_freq=FINAL_LO, h_freq=FINAL_HI, picks="eeg",
                 method="fir", phase="zero", verbose="ERROR")
    clean.set_eeg_reference(ref_channels="average", projection=False, verbose="ERROR")
    ica.apply(clean, exclude=excluded, verbose="ERROR")
    clean.set_eeg_reference(ref_channels="average", projection=False, verbose="ERROR")
    if clean.n_times != raw.n_times:
        raise RuntimeError("ICA application unexpectedly changed the sample count")
    clean.resample(SF_OUT, npad="auto", verbose="ERROR")
    clean.set_montage(MONTAGE, match_case=False, on_missing="ignore", verbose="ERROR")
    if timings is not None:
        timings["analysis_filter_ica_resample"] = time.perf_counter() - start
    return clean, good, bad, bad_reasons, channel_rows, component_rows, ica_seconds


def window_metrics(segment, sfreq):
    if segment.shape[1] == 0 or not np.isfinite(segment).all():
        return {"finite": False, "amp_p95_native": np.inf,
                "flat_channel_fraction": 1.0, "hf_ratio_30_45_over_1_45": np.nan,
                "discontinuity_ratio_p99_over_mad": np.nan}
    ptp = np.ptp(segment, axis=1)
    # Scale-free abrupt-change diagnostic: 99th-percentile first difference
    # relative to each channel's robust first-difference scale. This supplements
    # amplitude and high-frequency checks without a fixed voltage cutoff.
    first_diff = np.diff(segment, axis=1)
    diff_center = first_diff - np.median(first_diff, axis=1, keepdims=True)
    diff_scale = 1.4826 * np.median(np.abs(diff_center), axis=1)
    diff_p99 = np.percentile(np.abs(diff_center), 99, axis=1)
    discontinuity_ratio = float(np.nanmedian(diff_p99 / np.maximum(diff_scale, 1e-30)))
    f, p = welch(segment, fs=sfreq, window="hann",
                 nperseg=min(segment.shape[1], int(2 * sfreq)),
                 noverlap=0, axis=-1, scaling="density")
    total_mask = (f >= 1.0) & (f <= 45.0)
    high_mask = (f >= 30.0) & (f <= 45.0)
    if total_mask.sum() < 2 or high_mask.sum() < 2:
        hf_ratio = np.nan
    else:
        total = np.trapezoid(p[:, total_mask], f[total_mask], axis=1)
        high = np.trapezoid(p[:, high_mask], f[high_mask], axis=1)
        hf_ratio = float(np.nanmedian(high / np.maximum(total, 1e-30)))
    return {
        "finite": True,
        "amp_p95_native": float(np.percentile(ptp, 95)),
        "flat_channel_fraction": float(np.mean(np.std(segment, axis=1) <= 1e-12)),
        "hf_ratio_30_45_over_1_45": hf_ratio,
        "discontinuity_ratio_p99_over_mad": discontinuity_ratio,
    }


def extract_accepted_windows(clean, intervals, pid, *, signal=None):
    x = clean.get_data() if signal is None else signal
    sf = float(clean.info["sfreq"])
    n2 = int(round(2 * sf))
    n4 = int(round(4 * sf))
    qc_rows, interval_rows, candidates = [], [], []
    condition_metrics = {"EO": [], "EC": []}
    by_interval = {}

    # First pass: all non-overlapping two-second windows, retaining interval IDs.
    for it in intervals:
        key = (it["condition"], int(it["cycle"]))
        if it["precheck_reason"]:
            by_interval[key] = {"interval": it, "metrics": [], "qc_good": [], "accepted": []}
            continue
        start = int(round(it["start_s"] * sf))
        metrics = []
        for j in range(7):
            a = start + j * n2
            seg = x[:, a:a+n2]
            met = window_metrics(seg, sf)
            met.update({
                "participant_id": pid, "cycle": int(it["cycle"]),
                "condition": it["condition"], "qc_window_2s": j+1,
                "start_s": float(it["start_s"] + 2*j),
            })
            metrics.append(met)
            if met["finite"]:
                condition_metrics[it["condition"]].append(met)
        by_interval[key] = {"interval": it, "metrics": metrics, "qc_good": [], "accepted": []}

    # Robust within-recording, within-condition outlier thresholds. These are
    # not fixed voltage thresholds and never reject an entire participant.
    thresholds = {}
    for cond in ["EO", "EC"]:
        rows = condition_metrics[cond]
        amp = np.asarray([r["amp_p95_native"] for r in rows], float)
        hf = np.asarray([r["hf_ratio_30_45_over_1_45"] for r in rows if np.isfinite(r["hf_ratio_30_45_over_1_45"])], float)
        jump = np.asarray([r["discontinuity_ratio_p99_over_mad"] for r in rows if np.isfinite(r["discontinuity_ratio_p99_over_mad"])], float)
        if len(amp):
            med, scale = float(np.median(amp)), robust_mad(amp)
            amp_limit = med + 6.0 * scale if scale > 0 else np.inf
        else:
            amp_limit = np.inf
        if len(hf):
            med_hf, scale_hf = float(np.median(hf)), robust_mad(hf)
            hf_limit = min(1.0, med_hf + 6.0 * scale_hf) if scale_hf > 0 else np.inf
        else:
            hf_limit = np.inf
        if len(jump):
            med_jump, scale_jump = float(np.median(jump)), robust_mad(jump)
            jump_limit = med_jump + 6.0 * scale_jump if scale_jump > 0 else np.inf
        else:
            jump_limit = np.inf
        thresholds[cond] = {"amp_limit_within_recording": amp_limit,
                            "hf_ratio_limit_within_recording": hf_limit,
                            "discontinuity_limit_within_recording": jump_limit}

    # Second pass: flag the two-second windows; create six overlapped 4-s epochs
    # per interval only when both underlying 2-s windows pass.
    for key, payload in by_interval.items():
        it = payload["interval"]
        cond, cyc = key
        metrics = payload["metrics"]
        if it["precheck_reason"]:
            interval_rows.append({**it, "participant_id": pid,
                                  "clean_coverage_seconds": 0.0,
                                  "n_accepted_4s_epochs": 0,
                                  "usable_interval": False,
                                  "qc_reason": it["precheck_reason"]})
            continue
        qc_good = []
        for met in metrics:
            why = []
            if not met["finite"]:
                why.append("NONFINITE")
            if met["flat_channel_fraction"] > 0.10:
                why.append("MORE_THAN_10PCT_CHANNELS_FLAT_IN_WINDOW")
            if met["amp_p95_native"] > thresholds[cond]["amp_limit_within_recording"]:
                why.append("WITHIN_CONDITION_ROBUST_AMPLITUDE_OUTLIER")
            hf = met["hf_ratio_30_45_over_1_45"]
            if np.isfinite(hf) and hf > thresholds[cond]["hf_ratio_limit_within_recording"]:
                why.append("WITHIN_CONDITION_ROBUST_HIGH_FREQUENCY_OUTLIER")
            jump = met["discontinuity_ratio_p99_over_mad"]
            if np.isfinite(jump) and jump > thresholds[cond]["discontinuity_limit_within_recording"]:
                why.append("WITHIN_CONDITION_ROBUST_DISCONTINUITY_OUTLIER")
            met.update(thresholds[cond])
            met["bad_window"] = bool(why)
            met["bad_reasons"] = "|".join(why)
            qc_good.append(not why)
            qc_rows.append(met)
        payload["qc_good"] = qc_good

        covered_bins = np.zeros(7, dtype=bool)
        start = int(round(it["start_s"] * sf))
        accepted = []
        for j in range(6):
            if not (qc_good[j] and qc_good[j+1]):
                continue
            a = start + j*n2
            seg = x[:, a:a+n4]
            if seg.shape[1] == n4 and np.isfinite(seg).all():
                offset = float(it["start_s"] + 2*j)
                accepted.append({
                    "segment": seg.copy(), "condition": cond, "cycle": cyc,
                    "offset_s": offset, "interval_start_s": float(it["start_s"]),
                    "interval_id": f"{cond}_C{cyc}"
                })
                covered_bins[j:j+2] = True
        payload["accepted"] = accepted
        candidates.extend(accepted)
        clean_seconds = float(2.0 * covered_bins.sum())
        interval_rows.append({
            **it, "participant_id": pid,
            "clean_coverage_seconds": clean_seconds,
            "n_accepted_4s_epochs": len(accepted),
            "usable_interval": clean_seconds > 0,
            "qc_reason": "" if clean_seconds > 0 else "NO_ACCEPTED_4S_EPOCHS",
        })

    condition_summary = {}
    for cond in ["EO", "EC"]:
        rows = [r for r in interval_rows if r["condition"] == cond]
        good_intervals = sum(bool(r["usable_interval"]) for r in rows)
        clean_seconds = float(sum(r["clean_coverage_seconds"] for r in rows))
        condition_summary[cond] = {
            "valid_intervals": int(good_intervals),
            "clean_seconds": clean_seconds,
            "condition_usable": bool(
                good_intervals >= MIN_VALID_INTERVALS and
                clean_seconds >= MIN_CLEAN_SECONDS_PER_CONDITION
            )
        }
    bycycle = {(r["condition"], int(r["cycle"])): r for r in interval_rows}
    matched = [c for c in range(1, 6)
               if bycycle.get(("EO", c), {}).get("usable_interval", False)
               and bycycle.get(("EC", c), {}).get("usable_interval", False)]
    # Paired reactivity must itself have enough clean matched data. It is not
    # sufficient for EO and EC totals to pass using different unmatched cycles.
    matched_clean_seconds = float(sum(
        min(
            float(bycycle[("EO", c)]["clean_coverage_seconds"]),
            float(bycycle[("EC", c)]["clean_coverage_seconds"])
        ) for c in matched
    ))
    condition_summary["matched_valid_cycles"] = matched
    condition_summary["matched_clean_seconds"] = matched_clean_seconds
    condition_summary["paired_reactivity_usable"] = bool(
        len(matched) >= MIN_VALID_INTERVALS and
        matched_clean_seconds >= MIN_CLEAN_SECONDS_PER_CONDITION and
        condition_summary["EO"]["condition_usable"] and
        condition_summary["EC"]["condition_usable"]
    )
    return candidates, qc_rows, interval_rows, condition_summary


def compute_psd_and_features(accepted, channels, fmt, coverage, condition_summary, metadata):
    n_ch = len(channels)
    if not accepted:
        empty_epochs = {
            "epochs": np.empty((0, n_ch, int(4*SF_OUT)), np.float32),
            "conditions": np.asarray([], dtype=str),
            "cycles": np.asarray([], dtype=np.int16),
            "offsets_s": np.asarray([], dtype=np.float32),
            "interval_ids": np.asarray([], dtype=str),
            "channel_names": np.asarray(channels, dtype=str),
            "signal_scale": np.asarray(["volts" if fmt == "SET" else "unknown_native_numeric_scale"]),
        }
        empty_psd = {
            "freqs_hz": np.empty(0, np.float32),
            "epoch_psd": np.empty((0, n_ch, 0), np.float32),
            "conditions": np.asarray([], dtype=str),
            "cycles": np.asarray([], dtype=np.int16),
            "offsets_s": np.asarray([], dtype=np.float32),
            "EO_mean_psd": np.empty((0, 0), np.float32),
            "EC_mean_psd": np.empty((0, 0), np.float32),
        }
        empty_features = {
            "EO_valid_intervals": condition_summary["EO"]["valid_intervals"],
            "EC_valid_intervals": condition_summary["EC"]["valid_intervals"],
            "EO_clean_seconds": condition_summary["EO"]["clean_seconds"],
            "EC_clean_seconds": condition_summary["EC"]["clean_seconds"],
            "EO_condition_usable": False,
            "EC_condition_usable": False,
            "matched_valid_cycles": len(condition_summary["matched_valid_cycles"]),
            "matched_clean_seconds": condition_summary["matched_clean_seconds"],
            "paired_reactivity_usable": False,
        }
        if fmt == "SET":
            for region in REGION_COUNTS:
                empty_features[f"{region}_coverage"] = float(coverage.get(region, 0.0))
                empty_features[f"{region}_good_measured_channels"] = int(round(coverage.get(region, 0.0) * REGION_COUNTS[region]))
                for cond in ["EO", "EC"]:
                    for band in BANDS:
                        empty_features[f"{cond}_{region}_{band}_log10_uV2"] = np.nan
                        empty_features[f"{cond}_{region}_{band}_relative"] = np.nan
                    empty_features[f"{cond}_{region}_theta_beta_ratio_exploratory"] = np.nan
            for cond in ["EO", "EC"]:
                empty_features[f"posterior_{cond}_alpha_log10_uV2"] = np.nan
                empty_features[f"posterior_{cond}_IAF_hz"] = np.nan
                empty_features[f"posterior_{cond}_IAF_peak_height"] = np.nan
                empty_features[f"posterior_{cond}_aperiodic_exponent"] = np.nan
                empty_features[f"posterior_{cond}_aperiodic_offset"] = np.nan
                empty_features[f"posterior_{cond}_IAF_fit_ok"] = False
                empty_features[f"posterior_{cond}_IAF_r_squared"] = np.nan
            empty_features["posterior_coverage"] = np.nan
            empty_features["posterior_alpha_reactivity_log10_EC_minus_EO"] = np.nan
            empty_features["matched_cycle_posterior_alpha_reactivity_mean"] = np.nan
        else:
            for cond in ["EO", "EC"]:
                for band in BANDS:
                    empty_features[f"{cond}_global_{band}_relative_native"] = np.nan
                empty_features[f"{cond}_global_theta_beta_ratio_exploratory_native"] = np.nan
        return empty_epochs, empty_psd, empty_features

    freqs = None
    epochs, epoch_psds = [], []
    conds, cycles, offsets, interval_ids = [], [], [], []
    for item in accepted:
        seg = item["segment"]
        f, p = welch(
            seg, fs=SF_OUT, window="hann", nperseg=int(4*SF_OUT),
            noverlap=0, axis=-1, scaling="density"
        )
        if freqs is None:
            freqs = f
        epochs.append(seg.astype(np.float32, copy=False))
        epoch_psds.append(p.astype(np.float32, copy=False))
        conds.append(item["condition"])
        cycles.append(item["cycle"])
        offsets.append(item["offset_s"])
        interval_ids.append(item["interval_id"])

    psd_arr = np.stack(epoch_psds, axis=0)
    epoch_arr = np.stack(epochs, axis=0)
    condition_psd = {}
    condition_ok = {
        c: condition_summary[c]["condition_usable"] for c in ["EO", "EC"]
    }
    # Equal-weight the five protocol cycles. Do not let an interval with more
    # accepted overlapping epochs dominate the participant-level spectrum.
    for cond in ["EO", "EC"]:
        cycle_means = []
        for cyc in sorted({int(cycles[i]) for i, c in enumerate(conds) if c == cond}):
            ix = [i for i, c in enumerate(conds) if c == cond and int(cycles[i]) == cyc]
            if ix:
                cycle_means.append(np.mean(psd_arr[ix], axis=0))
        if cycle_means and condition_ok[cond]:
            condition_psd[cond] = np.mean(np.stack(cycle_means, axis=0), axis=0)

    epochs_bundle = {
        "epochs": epoch_arr,
        "conditions": np.asarray(conds, dtype=str),
        "cycles": np.asarray(cycles, dtype=np.int16),
        "offsets_s": np.asarray(offsets, dtype=np.float32),
        "interval_ids": np.asarray(interval_ids, dtype=str),
        "channel_names": np.asarray(channels, dtype=str),
        "signal_scale": np.asarray(["volts" if fmt == "SET" else "unknown_native_numeric_scale"]),
    }
    psd_bundle = {
        "freqs_hz": np.asarray(freqs, dtype=np.float32),
        "epoch_psd": psd_arr,
        "conditions": np.asarray(conds, dtype=str),
        "cycles": np.asarray(cycles, dtype=np.int16),
        "offsets_s": np.asarray(offsets, dtype=np.float32),
        "EO_mean_psd": np.asarray(condition_psd.get("EO", np.empty((0, 0))), dtype=np.float32),
        "EC_mean_psd": np.asarray(condition_psd.get("EC", np.empty((0, 0))), dtype=np.float32),
    }

    features = {
        "EO_valid_intervals": condition_summary["EO"]["valid_intervals"],
        "EC_valid_intervals": condition_summary["EC"]["valid_intervals"],
        "EO_clean_seconds": condition_summary["EO"]["clean_seconds"],
        "EC_clean_seconds": condition_summary["EC"]["clean_seconds"],
        "EO_condition_usable": condition_summary["EO"]["condition_usable"],
        "EC_condition_usable": condition_summary["EC"]["condition_usable"],
        "matched_valid_cycles": len(condition_summary["matched_valid_cycles"]),
        "matched_clean_seconds": condition_summary["matched_clean_seconds"],
        "paired_reactivity_usable": condition_summary["paired_reactivity_usable"],
    }

    def integrate(power, lo, hi, include_hi=False):
        mask = (freqs >= lo) & ((freqs <= hi) if include_hi else (freqs < hi))
        return float(np.trapezoid(power[mask], freqs[mask])) if mask.sum() >= 2 else np.nan

    band_masks = {
        name: ((freqs >= lo) & ((freqs <= hi) if name == "beta" else (freqs < hi)))
        for name, (lo, hi) in BANDS.items()
    }

    if fmt == "SET":
        channel_index = {name: i for i, name in enumerate(channels)}
        # Region features use only original measured good channels. No interpolated
        # values are generated or allowed into the regional mean.
        for region, n_expected in REGION_COUNTS.items():
            rch = [c for c in channels if c in REGION and REGION[c] == region]
            cov = float(coverage.get(region, 0.0))
            features[f"{region}_coverage"] = cov
            features[f"{region}_good_measured_channels"] = len(rch)
            for cond in ["EO", "EC"]:
                for band in BANDS:
                    features[f"{cond}_{region}_{band}_log10_uV2"] = np.nan
                    features[f"{cond}_{region}_{band}_relative"] = np.nan
                if not condition_ok[cond] or cov < MIN_REGION_COVERAGE or not rch:
                    continue
                pmat = condition_psd[cond][[channel_index[c] for c in rch], :] * 1e12  # V^2 -> uV^2
                rp = np.mean(pmat, axis=0)
                total = integrate(rp, 1.0, 30.0, include_hi=True)
                regional_band_power = {}
                for band, mask in band_masks.items():
                    val = float(np.trapezoid(rp[mask], freqs[mask])) if mask.sum() >= 2 else np.nan
                    regional_band_power[band] = val
                    features[f"{cond}_{region}_{band}_log10_uV2"] = (
                        float(np.log10(max(val, 1e-30))) if np.isfinite(val) else np.nan
                    )
                    features[f"{cond}_{region}_{band}_relative"] = (
                        float(val / max(total, 1e-30)) if np.isfinite(val) and np.isfinite(total) else np.nan
                    )
                theta_power = regional_band_power.get("theta", np.nan)
                beta_power = regional_band_power.get("beta", np.nan)
                features[f"{cond}_{region}_theta_beta_ratio_exploratory"] = (
                    float(theta_power / beta_power)
                    if np.isfinite(theta_power) and np.isfinite(beta_power) and beta_power > 0
                    else np.nan
                )

        posterior_channels = [c for c in channels if c in REGION and REGION[c] in {"parietal", "occipital"}]
        posterior_expected = REGION_COUNTS["parietal"] + REGION_COUNTS["occipital"]
        posterior_coverage = len(posterior_channels) / posterior_expected
        features["posterior_coverage"] = posterior_coverage
        posterior_alpha_logs = {}
        posterior_cycle_reactivity = []
        for cond in ["EO", "EC"]:
            features[f"posterior_{cond}_alpha_log10_uV2"] = np.nan
            features[f"posterior_{cond}_IAF_hz"] = np.nan
            features[f"posterior_{cond}_IAF_peak_height"] = np.nan
            features[f"posterior_{cond}_aperiodic_exponent"] = np.nan
            features[f"posterior_{cond}_aperiodic_offset"] = np.nan
            features[f"posterior_{cond}_IAF_fit_ok"] = False
            features[f"posterior_{cond}_IAF_r_squared"] = np.nan
            if not condition_ok[cond] or posterior_coverage < MIN_REGION_COVERAGE or not posterior_channels:
                continue
            pmat = condition_psd[cond][[channel_index[c] for c in posterior_channels], :] * 1e12
            pp = np.mean(pmat, axis=0)
            alpha_power = integrate(pp, 8.0, 13.0)
            if np.isfinite(alpha_power):
                posterior_alpha_logs[cond] = float(np.log10(max(alpha_power, 1e-30)))
                features[f"posterior_{cond}_alpha_log10_uV2"] = posterior_alpha_logs[cond]
            if HAVE_FOOOF:
                try:
                    fm = FOOOF(
                        peak_width_limits=[1.0, 6.0], max_n_peaks=6,
                        peak_threshold=2.0, min_peak_height=0.0,
                        aperiodic_mode="fixed", verbose=False
                    )
                    fm.fit(freqs, pp, freq_range=[2.0, 30.0])
                    ap = np.asarray(fm.aperiodic_params_, dtype=float)
                    features[f"posterior_{cond}_aperiodic_offset"] = float(ap[0]) if len(ap) else np.nan
                    features[f"posterior_{cond}_aperiodic_exponent"] = float(ap[1]) if len(ap) > 1 else np.nan
                    fit_r2 = float(getattr(fm, "r_squared_", np.nan))
                    features[f"posterior_{cond}_IAF_r_squared"] = fit_r2
                    peaks = np.asarray(fm.peak_params_, dtype=float)
                    candidates = peaks[(peaks[:, 0] >= 6.0) & (peaks[:, 0] <= 13.0)] if peaks.size else np.empty((0, 3))
                    # Only report an IAF peak when the aperiodic/peak model fit
                    # passes a prespecified quality check.
                    if len(candidates) and np.isfinite(fit_r2) and fit_r2 >= 0.80:
                        best = int(np.argmax(candidates[:, 1]))
                        features[f"posterior_{cond}_IAF_hz"] = float(candidates[best, 0])
                        features[f"posterior_{cond}_IAF_peak_height"] = float(candidates[best, 1])
                        features[f"posterior_{cond}_IAF_fit_ok"] = True
                except Exception as exc:
                    features[f"posterior_{cond}_IAF_fit_error"] = f"{type(exc).__name__}: {exc}"

        features["posterior_alpha_reactivity_log10_EC_minus_EO"] = (
            posterior_alpha_logs["EC"] - posterior_alpha_logs["EO"]
            if "EO" in posterior_alpha_logs and "EC" in posterior_alpha_logs
            and condition_summary["paired_reactivity_usable"] else np.nan
        )

        if condition_summary["paired_reactivity_usable"] and posterior_coverage >= MIN_REGION_COVERAGE and posterior_channels:
            for cyc in condition_summary["matched_valid_cycles"]:
                idx_eo = [i for i, a in enumerate(accepted) if a["condition"] == "EO" and a["cycle"] == cyc]
                idx_ec = [i for i, a in enumerate(accepted) if a["condition"] == "EC" and a["cycle"] == cyc]
                if not idx_eo or not idx_ec:
                    continue
                pe = np.mean(psd_arr[idx_eo][:, [channel_index[c] for c in posterior_channels], :], axis=(0, 1)) * 1e12
                pc = np.mean(psd_arr[idx_ec][:, [channel_index[c] for c in posterior_channels], :], axis=(0, 1)) * 1e12
                ae = integrate(pe, 8.0, 13.0)
                ac = integrate(pc, 8.0, 13.0)
                if np.isfinite(ae) and np.isfinite(ac):
                    posterior_cycle_reactivity.append(np.log10(max(ac, 1e-30)) - np.log10(max(ae, 1e-30)))
        features["matched_cycle_posterior_alpha_reactivity_mean"] = (
            float(np.mean(posterior_cycle_reactivity)) if len(posterior_cycle_reactivity) >= MIN_VALID_INTERVALS else np.nan
        )

    else:
        # No channel identity/unit/reference is available: only scale-free global
        # relative band power. Never produce regional, posterior, IAF or absolute MAT power.
        for cond in ["EO", "EC"]:
            for band in BANDS:
                features[f"{cond}_global_{band}_relative_native"] = np.nan
            features[f"{cond}_global_theta_beta_ratio_exploratory_native"] = np.nan
            if not condition_ok[cond] or cond not in condition_psd:
                continue
            gp = np.mean(condition_psd[cond], axis=0)
            total = integrate(gp, 1.0, 30.0, include_hi=True)
            global_band_power = {}
            for band, mask in band_masks.items():
                val = float(np.trapezoid(gp[mask], freqs[mask])) if mask.sum() >= 2 else np.nan
                global_band_power[band] = val
                features[f"{cond}_global_{band}_relative_native"] = (
                    float(val / max(total, 1e-30)) if np.isfinite(val) and np.isfinite(total) else np.nan
                )
            if np.isfinite(global_band_power.get("theta", np.nan)) and np.isfinite(global_band_power.get("beta", np.nan)) and global_band_power["beta"] > 0:
                features[f"{cond}_global_theta_beta_ratio_exploratory_native"] = float(global_band_power["theta"] / global_band_power["beta"])

    return epochs_bundle, psd_bundle, features

# New integration adapter: no dataset labels, Kaggle, MAT reader or publishing.
# Source functions above are unchanged; shared format branches are never called as MAT.
def extract_set_features(path, recording_id, *, verified_hashes=None):
    path = Path(path)
    if path.suffix.lower() != '.set':
        raise ValueError('Only compatible EEGLAB SET recordings are supported')
    raw = clean = None
    timings = {}
    try:
        start = time.perf_counter()
        raw, meta, _ = load_set(recording_id, path, verified_hashes=verified_hashes)
        timings["set_load"] = time.perf_counter() - start
        start = time.perf_counter()
        raw_qc = full_recording_qc(raw, 'SET')
        events = events_from_raw(raw, None)
        build_intervals(events, raw.n_times / SF_RAW)
        timings["raw_qc_and_events"] = time.perf_counter() - start
        clean, good, bad, reasons, channel_rows, component_rows, ica_seconds = clean_set(raw, timings=timings)
        start = time.perf_counter()
        signal = clean.get_data()
        if not np.isfinite(signal).all():
            raise ValueError('Nonfinite cleaned signal')
        if abs(clean.n_times - int(round(raw.n_times * SF_OUT / SF_RAW))) > 1:
            raise ValueError('Resampling length mismatch')
        intervals = build_intervals(events, clean.n_times / SF_OUT)
        coverage = {r: sum(REGION[c] == r for c in good) / REGION_COUNTS[r] for r in REGION_COUNTS}
        accepted, segment_qc, interval_qc, summary = extract_accepted_windows(clean, intervals, recording_id, signal=signal)
        del signal
        timings["segment_quality"] = time.perf_counter() - start
        start = time.perf_counter()
        epochs, psd, features = compute_psd_and_features(accepted, good, 'SET', coverage, summary, meta)
        timings["spectral_features"] = time.perf_counter() - start
        return features, dict(raw_qc=raw_qc, metadata=meta, coverage=coverage, condition_summary=summary,
                              processing_seconds=timings,
                              channel_qc=channel_rows, component_qc=component_rows, interval_qc=interval_qc,
                              segment_qc=segment_qc), epochs, psd
    finally:
        for obj in (raw, clean):
            if obj is not None:
                obj.close()
        gc.collect()
