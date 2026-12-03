# Resting-state EEG: original preprocessing and fitting

These are source-derived adaptations of the recovered project code, not the production endpoint. Do not treat a study result produced by a new environment as archive parity without comparing the archived feature tables and scores in an approved workspace.

| File | Source and purpose |
| --- | --- |
| `preprocess_resting_state.py` | Original upstream EEG preprocessing notebook, zero-indexed cell 0. Retains its scientific constants, montage, EEGLAB/sidecar loader, PyPREP, Picard ICA and ICLabel, filter/segment/window QC, Welch and spectral feature routines. Single-record local driver replaces outer batching and notebook configuration; no package installation, checkpoint upload, or hard-coded project account or study identifiers. Original processing helpers are retained; CLI deliberately accepts SET only. |
| `recover_spectra.py` | Exact reusable feature recovery functions from upstream EEG notebook cell 2, retained for original archived PSD-only recovery from accepted cleaned epochs; returns spectra and features in memory, with no filesystem writes, upload or archive-recovery automation. |
| `fit_eeg_branches.py` | Class definitions, feature order and branch fitting calls derived from the exact base fusion training source. Includes the selected residual MLP and the archived logistic comparator. The full [fusion research source](../fusion/README.md) establishes fold assembly, seed generation and artifact output; this module does not define new split rules. |

Original notebook SHA-256: `e9cffbf6c0901b040aff01a129790f320e5fc0077add27a0fcfbefb270fe5aeb`; cell 0 source SHA-256: `c979b1f2ad995b77152e8de3b11784072cd425f8df2e66d2b8ef35bb54f8c4bf`; cell 2 source SHA-256: `fc0d4e0ed7424a0c8db9b8583ee2be83e81c3a448bd87dbe24c3b421d705fcb8`. Archived base `TRAINING_SOURCE.py` SHA-256: `6958796892919a0a188489fc541c0a94be4e1819906b604175bc12efca86f435`.


## Replay the upstream batch and repair sequence

1. Use the [original batch and audit adapters](BATCH_PREPROCESSING.md) for exact recording discovery, sidecars, the 592-case upstream manifest, local HBNPACK checkpoints and the original audit. Start with `--inventory-only`.
2. Use [the recorded PSD-only recovery and local merge](PSD_RECOVERY.md) with the audit and matching pre-repair pack release. The full recorded stage expects 91 recoveries and preserves feature ordering, archive manifests and unchanged members. The exploratory MAT results remain excluded from the selected SET classifier inputs.
3. Compare the staged outputs only with a matching, authorized archived release. Use the separate [historical environment evidence](../environment/README.md) and [numerical parity results](../verification/README.md) as evidence for what was tested, not as an end-to-end raw EEG replay.

## Run the source-derived SET stage locally

Use an existing approved scientific environment. The EEG notebook specified MNE `1.13.2`, FOOOF `1.1.1`, PyPREP, python-picard, mne-icalabel, NumPy, pandas and SciPy. Package names without versions here are **not** assumed to be locked. Branch fitting also requires PyTorch and scikit-learn. The new CLI refuses to quietly drop posterior features when FOOOF is unavailable.

Provide a private JSON file outside Git, with `participant_id`, `diagnosis` (ADHD or NoDX), `set_path` (absolute), and optional `cohort_block` and `data_location` from the authorized manifest. Use the original matched channels sidecar and accompanying FDT if the SET requires one. The output folder must not exist and must be outside Git.

```sh
python research/eeg/preprocess_resting_state.py \
  --record /approved/private/record.json --output /approved/private/new-eeg-output
```

The local driver writes per-record accepted epochs, spectra, features, event/QC logs and feature/status CSVs. Those outputs remain restricted even without the original recording. For study training, use the archived output lineage rather than treating independently regenerated per-record outputs as a replacement. The exact authorized pre-repair packs and post-merge feature snapshot, pinned full runtime, and an authorized parity run are still required to validate the archived cohort merge. The archived MAT branch is not part of the final classification input. Do not feed EEG browser values, eyes-open-only recordings, MAT data or newly guessed feature values into the final training roster.

`fit_eeg_branches.py` expects the archived 37 EC feature columns already joined in the authorized fold order. It retains the training-only standardizer, median imputer, 37 missingness indicators, second standardizer, and selected residual MLP fitting configuration. Pass archived seeds as supplied by the base/fusion training pipeline; never fit on held-out or historical records.

### Remaining reproduction gates

- **Source orchestration:** The scientific batch, audit, PSD-only selection, and local merge are now available. Historical remote upload, credentials, compaction and cloud-only monitoring were intentionally not ported. The original branch results were observed in archive logs, not re-executed on original waveforms here.
- **Data and provenance:** Provide the approved raw SET/FDT and sidecars, the authoritative original/upstream source and release manifests, the specific PSD recovery targets and merge evidence, the final feature table, and the archived cohort/fold manifests. No restricted participant or payload data are shipped.
- **Environment and parity:** Compare against the original package/environment manifest, including the measured NumPy/SciPy and validated PyPREP, python-picard, mne-icalabel, scikit-learn and Torch builds. The pin information above is partial. No raw study processing, archived-feature equivalence check or model refit was performed during the adaptation.
