# Base training source

[`training_source.py`](training_source.py) adapts the actual archived `TRAINING_SOURCE.py` to take explicitly configured private inputs. It retains all base classifiers and the historical base-only comparison. For the final AMFN Model 3 experiment, use the [final fusion workflow](../fusion/README.md); it consumes the definitions before the base-only comparison, not the earlier comparison or its out-of-fold predictions.

## Provenance

- Original: `TRAINING_SOURCE.py`, archived base experiment, matching cell 31 (zero-indexed) of the combined research notebook except for a trailing line-ending difference.
- Original archive SHA-256: `94261dab57590e85e5d13592b8b22f0ebf32012807afa808cfde80c61395c745`.
- Original member SHA-256: `6958796892919a0a188489fc541c0a94be4e1819906b604175bc12efca86f435`.
- Adaptation SHA-256: `6f52d15efb72b4e3d93789ea82118daf938e6d713a29eba85b4b02e1ed28d39d`.
- Changes: read the same 13 approved exclusions from a private one-column CSV; select exact private inputs, caches and output root by configuration; snapshot this source file instead of reading notebook state. Original cohort, fold and artifact checks remain. The optional input subtrees for exploratory inventory and candidate comparison are scanned only under the configured input root, as in the original experiment.

## Private inputs and execution

Copy [config.example.json](config.example.json) to a private directory outside this Git checkout. Supply absolute paths or paths relative to that copy. No original participant lists, rows, weights, checkpoints or passwords belong in the configuration or this repository.

| Key | Authorized file or directory |
| --- | --- |
| `input_root` | Root of the scoped historical input bundle; optional manifest/dictionary/task discovery stays below this root. |
| `output_root` | Existing private output directory outside the checkout and separate from all inputs. |
| `eeg_features_csv` | Exact original EEG participant feature table, including labels, processing metadata and the 37 eyes-closed features. |
| `frozen_split_csv` | Original 544-person split manifest; includes `participant_id` and `partition`. |
| `qc_exclusions_csv` | `participant_id` only, with exactly the 13 approved EEG-quality exclusions. Do not infer these from model outcomes. The original downstream roster hashes must still match. |
| `historical_outer_folds_csv` | Exact historical 646-row manifest before QC removal, including `participant_id`, `target`, `repeat` and `outer_fold`. The filtered 620-row fold hash must match. |
| `saat_csv`, `nih_scores_csv`, `age_metadata_tsv` | Original ACE_SAAT, NIH Toolbox release 11 and HBN participant metadata exports with their original schema. Browser estimates are not substitutes. |
| `regional_cache`, `deep_cache` | Exact historical MRI feature-cache ZIPs or extracted directories; original per-member file digests are checked. |
| `mri_root` | Private DeepMRIPrep inventory and required maps (raw uploads alone are insufficient). |
| `resume_directory` | Null for base-only runs. Optional for final fusion; only resume a trusted run previously generated under the configured output root. |

From the repository root:

```sh
python research/base/training_source.py --config /path/to/private/config.json --check-config
# Optional earlier experiment, not required before running final fusion:
python research/base/training_source.py --config /path/to/private/config.json
```

The first command validates only path settings; it does not read study tables or train. Do not use Python optimization flags: archive validation relies on assertions. Use an isolated research environment with NumPy, pandas, SciPy, scikit-learn, joblib, threadpoolctl, PyTorch, and nibabel. Some archived comparison branches conditionally use CatBoost or TabPFN; the latter's optional installation setting stays disabled. The deployed runtime lock is not proof of the complete historical training environment. Keep stdout, cache files and newly generated per-participant outputs in authorized private storage. Do not execute against shared/untrusted archives or publish generated model artifacts.

Static comparison verified the original member and preserved numerical functions/classes and experiment sections. Lightweight synthetic checks covered config paths and the 13-row uniqueness guard. No private data run, retraining or full-environment reproduction was attempted.
