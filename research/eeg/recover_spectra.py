'Exact reusable PSD recovery functions from the original EEG recovery notebook cell.'

import re
import numpy as np
import pandas as pd
from scipy.signal import welch

VERSION = "HBN_EEG_PYTHON_V8_0_2026-11-17"
BANDS = {"delta": (1.,4.), "theta": (4.,8.), "alpha": (8.,13.), "beta": (13.,30.)}
REGIONS = {"frontal":30, "central":33, "temporal":8, "parietal":37, "occipital":20}

try:
    from fooof import FOOOF
    HAVE_FOOOF = True
except Exception:
    FOOOF, HAVE_FOOOF = None, False

def integrate(freq, p, lo, hi, inclusive=False):
    m = (freq >= lo) & ((freq <= hi) if inclusive else (freq < hi))
    return float(np.trapezoid(p[m], freq[m])) if m.sum() >= 2 else np.nan

def rebuild_features(pid, fmt, epz, qc, old, channel_qc):
    x = np.asarray(epz["epochs"])
    cond = np.asarray(epz["conditions"]).astype(str)
    cyc = np.asarray(epz["cycles"], dtype=int)
    offs = np.asarray(epz["offsets_s"], dtype=np.float32)
    intids = np.asarray(epz["interval_ids"]).astype(str)
    ch = np.asarray(epz["channel_names"]).astype(str)

    if x.ndim != 3 or x.shape[-1] != 1000 or x.shape[1] != len(ch):
        raise ValueError(f"Invalid epochs tensor: {x.shape}")
    if not np.isfinite(x).all() or len(x) == 0:
        raise ValueError("Epoch tensor empty or non-finite")
    if not (len(cond) == len(cyc) == len(offs) == len(intids) == len(x)):
        raise ValueError("Epoch metadata lengths do not agree")
    if not set(cond).issubset({"EO","EC"}) or not set(cyc).issubset({1,2,3,4,5}):
        raise ValueError("Unexpected condition/cycle values")
    if len(set(ch)) != len(ch):
        raise ValueError("Duplicate channels")

    # Exact V8 spectral settings, recomputed from the stored cleaned epochs.
    f = None
    pp = []
    for ep in x:
        ff, p = welch(
            ep.astype(np.float64, copy=False), fs=250.0, window="hann",
            nperseg=1000, noverlap=0, axis=-1, scaling="density"
        )
        if f is None:
            f = ff
        pp.append(p.astype(np.float32))

    psd = np.stack(pp)
    f = np.asarray(f, dtype=np.float32)

    if psd.shape != (len(x), len(ch), 501) or not np.isfinite(psd).all() or (psd < 0).any():
        raise ValueError("Recomputed PSD shape/value check failed")

    cs = qc.get("condition_summary", {})
    usable = {c: bool(cs.get(c,{}).get("condition_usable",False)) for c in ("EO","EC")}
    means = {}

    for c in ("EO","EC"):
        cycle_means = []
        for k in sorted(set(cyc[cond == c].tolist())):
            ix = np.where((cond == c) & (cyc == k))[0]
            if len(ix):
                cycle_means.append(psd[ix].mean(axis=0))
        if cycle_means and usable[c]:
            means[c] = np.stack(cycle_means).mean(axis=0)

    psd_bundle = {
        "freqs_hz": f, "epoch_psd": psd, "conditions": cond,
        "cycles": cyc.astype(np.int16), "offsets_s": offs,
        "EO_mean_psd": np.asarray(means.get("EO",np.empty((0,0))),dtype=np.float32),
        "EC_mean_psd": np.asarray(means.get("EC",np.empty((0,0))),dtype=np.float32)
    }

    feat = dict(old)
    feat.update({
        "EO_valid_intervals": int(cs.get("EO",{}).get("valid_intervals",0)),
        "EC_valid_intervals": int(cs.get("EC",{}).get("valid_intervals",0)),
        "EO_clean_seconds": float(cs.get("EO",{}).get("clean_seconds",0.)),
        "EC_clean_seconds": float(cs.get("EC",{}).get("clean_seconds",0.)),
        "EO_condition_usable": usable["EO"], "EC_condition_usable": usable["EC"],
        "matched_valid_cycles": len(cs.get("matched_valid_cycles",[])),
        "matched_clean_seconds": float(cs.get("matched_clean_seconds",0.)),
        "paired_reactivity_usable": bool(cs.get("paired_reactivity_usable",False)),
    })

    masks = {
        b: (f >= lo) & ((f <= hi) if b == "beta" else (f < hi))
        for b,(lo,hi) in BANDS.items()
    }

    if fmt == "SET":
        good = channel_qc[channel_qc["status"].astype(str) == "GOOD_MEASURED"]
        region_of = dict(zip(good["channel"].astype(str), good["region"].astype(str)))
        ch_idx = {v:i for i,v in enumerate(ch)}
        coverage = qc.get("regional_coverage",{})

        for region, expected in REGIONS.items():
            rch = [v for v in ch if region_of.get(v) == region]
            cov = float(coverage.get(region, len(rch)/expected))
            feat[f"{region}_coverage"] = cov
            feat[f"{region}_good_measured_channels"] = len(rch)

            for c in ("EO","EC"):
                for b in BANDS:
                    feat[f"{c}_{region}_{b}_log10_uV2"] = np.nan
                    feat[f"{c}_{region}_{b}_relative"] = np.nan
                feat[f"{c}_{region}_theta_beta_ratio_exploratory"] = np.nan

                if not usable[c] or cov < .70 or not rch or c not in means:
                    continue

                rp = means[c][[ch_idx[v] for v in rch]].mean(axis=0) * 1e12
                total = integrate(f,rp,1,30,True)
                bp = {}

                for b,mask in masks.items():
                    val = float(np.trapezoid(rp[mask],f[mask])) if mask.sum() >= 2 else np.nan
                    bp[b] = val
                    feat[f"{c}_{region}_{b}_log10_uV2"] = np.log10(max(val,1e-30)) if np.isfinite(val) else np.nan
                    feat[f"{c}_{region}_{b}_relative"] = val/max(total,1e-30) if np.isfinite(val) and np.isfinite(total) else np.nan

                feat[f"{c}_{region}_theta_beta_ratio_exploratory"] = (
                    bp["theta"]/bp["beta"] if np.isfinite(bp["theta"]) and np.isfinite(bp["beta"]) and bp["beta"]>0 else np.nan
                )

        post = [v for v in ch if region_of.get(v) in {"parietal","occipital"}]
        post_cov = len(post)/57.0
        feat["posterior_coverage"] = post_cov
        post_alpha = {}

        for c in ("EO","EC"):
            feat[f"posterior_{c}_alpha_log10_uV2"] = np.nan
            for k in ("IAF_hz","IAF_peak_height","aperiodic_exponent","aperiodic_offset","IAF_r_squared"):
                feat[f"posterior_{c}_{k}"] = np.nan
            feat[f"posterior_{c}_IAF_fit_ok"] = False

            if not usable[c] or post_cov < .70 or not post or c not in means:
                continue

            ppst = means[c][[ch_idx[v] for v in post]].mean(axis=0) * 1e12
            apow = integrate(f,ppst,8,13)

            if np.isfinite(apow):
                post_alpha[c] = np.log10(max(apow,1e-30))
                feat[f"posterior_{c}_alpha_log10_uV2"] = post_alpha[c]

            if HAVE_FOOOF:
                try:
                    fm = FOOOF(peak_width_limits=[1.,6.], max_n_peaks=6, peak_threshold=2.,
                               min_peak_height=0., aperiodic_mode="fixed", verbose=False)
                    fm.fit(f,ppst,freq_range=[2.,30.])
                    ap = np.asarray(fm.aperiodic_params_,float)
                    feat[f"posterior_{c}_aperiodic_offset"] = float(ap[0]) if len(ap) else np.nan
                    feat[f"posterior_{c}_aperiodic_exponent"] = float(ap[1]) if len(ap)>1 else np.nan
                    r2 = float(getattr(fm,"r_squared_",np.nan))
                    feat[f"posterior_{c}_IAF_r_squared"] = r2
                    peaks = np.asarray(fm.peak_params_,float)
                    peaks = peaks[(peaks[:,0]>=6)&(peaks[:,0]<=13)] if peaks.size else np.empty((0,3))
                    if len(peaks) and np.isfinite(r2) and r2 >= .80:
                        j = int(np.argmax(peaks[:,1]))
                        feat[f"posterior_{c}_IAF_hz"] = float(peaks[j,0])
                        feat[f"posterior_{c}_IAF_peak_height"] = float(peaks[j,1])
                        feat[f"posterior_{c}_IAF_fit_ok"] = True
                except Exception as e:
                    feat[f"posterior_{c}_IAF_fit_error"] = f"{type(e).__name__}: {e}"

        feat["posterior_alpha_reactivity_log10_EC_minus_EO"] = (
            post_alpha["EC"] - post_alpha["EO"]
            if "EC" in post_alpha and "EO" in post_alpha and cs.get("paired_reactivity_usable",False)
            else np.nan
        )

        reactivity = []
        if cs.get("paired_reactivity_usable",False) and post_cov >= .70 and post:
            pi = [ch_idx[v] for v in post]
            for k in cs.get("matched_valid_cycles",[]):
                ei = np.where((cond=="EO") & (cyc==int(k)))[0]
                ci = np.where((cond=="EC") & (cyc==int(k)))[0]
                if len(ei) and len(ci):
                    pe = psd[ei][:,pi,:].mean(axis=(0,1))*1e12
                    pc = psd[ci][:,pi,:].mean(axis=(0,1))*1e12
                    ae, ac = integrate(f,pe,8,13), integrate(f,pc,8,13)
                    if np.isfinite(ae) and np.isfinite(ac):
                        reactivity.append(np.log10(max(ac,1e-30))-np.log10(max(ae,1e-30)))

        feat["matched_cycle_posterior_alpha_reactivity_mean"] = (
            float(np.mean(reactivity)) if len(reactivity)>=3 else np.nan
        )

    elif fmt == "MAT":
        # MAT remains anonymous-channel / unknown-unit / exploratory only.
        for key in list(feat):
            if re.search(r"(?:^|_)(?:frontal|central|temporal|parietal|occipital|posterior)_",str(key),re.I):
                feat.pop(key,None)

        for c in ("EO","EC"):
            for b in BANDS:
                feat[f"{c}_global_{b}_relative_native"] = np.nan
            feat[f"{c}_global_theta_beta_ratio_exploratory_native"] = np.nan

            if not usable[c] or c not in means:
                continue

            gp = means[c].mean(axis=0)
            total = integrate(f,gp,1,30,True)
            bp = {}

            for b,mask in masks.items():
                val = float(np.trapezoid(gp[mask],f[mask])) if mask.sum() >= 2 else np.nan
                bp[b] = val
                feat[f"{c}_global_{b}_relative_native"] = val/max(total,1e-30) if np.isfinite(val) and np.isfinite(total) else np.nan

            if np.isfinite(bp["theta"]) and np.isfinite(bp["beta"]) and bp["beta"]>0:
                feat[f"{c}_global_theta_beta_ratio_exploratory_native"] = bp["theta"]/bp["beta"]

        feat["mat_global_features_exploratory_only"] = True
        feat["regional_features_allowed"] = False
        feat["absolute_power_allowed"] = False

    else:
        raise ValueError(f"Unknown format: {fmt}")

    feat["psd_recomputed_from_saved_clean_epochs"] = True
    feat["psd_recompute_method"] = "V8 SciPy Welch: fs=250, Hann, nperseg=1000, noverlap=0, density"
    return psd_bundle, feat, usable, bool(cs.get("paired_reactivity_usable",False))
