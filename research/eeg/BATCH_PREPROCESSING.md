# Original EEG batch, checkpoints, and release audit

The upstream notebook scheduled 592 participants (521 SET and 71 MAT). This is not the final 390-participant multimodal experiment: only the original eligible SET eyes-closed rows from the authorized release were used in that experiment. The exploratory MAT branch is restored here strictly to reconstruct the historical upstream release; it is not an alternative input for AMFN Model 3.

## Scientific source

- The exact original notebook SHA-256 is `e9cffbf6c0901b040aff01a129790f320e5fc0077add27a0fcfbefb270fe5aeb`. Cell 0 source SHA-256 is `c979b1f2ad995b77152e8de3b11784072cd425f8df2e66d2b8ef35bb54f8c4bf`.
- `batch_storage.py` is ported from cell 0: identical raw discovery patterns and deterministic selection, complete-member rules, HBNPACK header/payload manifest, report aggregation, status upsert and pack writer. `run_preprocessing_batch.py` calls the already-extracted original science routines for SET and exploratory MAT; it does not reproduce filtering, QC or feature extraction separately.
- `audit_release.py` is ported from cell 1 (source SHA-256 `7ffa38cd2d2586ebf58c11acc1fb829da7e3f69710ec46eb0ba6b376fe507771`). The audit's data-validation and recomputation helpers and report keys are retained; its mount discovery, interactive identifiers and table rendering were removed. This is a structural/PSD-integrity audit, not a raw ICA or numerical parity rerun.

## Authorized inputs and local handoff

Keep the input and output roots outside Git and under the applicable data-use agreement.

1. Provide the original raw export root containing `participants/` and `participants_additions/`, the exact `analysis_cohort_592.csv`, the authorized three-row `excluded_missing_required_fields_3.csv` (including its original reasons), and the archived source `pipeline_config.json`. Obtain those inputs through the authorized study release. No copied roster or raw data is distributed here.
2. The resolver uses the original `*_task-RestingState_eeg.set` and `RestingState.mat` discovery. SET data need the matching `*_channels.tsv` with the original channel units/order and linked FDT where the SET format requires it. Ambiguous or incomplete input stops the run. To check availability and the original format counts without preprocessing, pass `--inventory-only`.
3. The private stage keeps `chunks/participants_*.hbnpack`, processing status/roster and feature/QC reports. Checkpoints are written after each 40 attempted participants and after the final partial batch; exact archived output-member names and pack indexing are unchanged. Use the same stage to resume; use `--restore /authorized/earlier-stage` only to import a complete checkpoint into an empty stage. Missing or inconsistent terminal status is not silently trusted. The directory lock prevents ordinary concurrent local writers.
4. For an audit, use the original-reconstructed local stage or an authorized archived source release. The output must be a new separate private directory. `--verify-raw-hashes` opts into expensive hashes; basic presence checks are the original default. The `packed_but_invalid_participants.csv` report is the input to [the historical PSD recovery procedure](PSD_RECOVERY.md).

```sh
python research/eeg/run_preprocessing_batch.py \
  --raw-root /approved/eeg/raw \
  --cohort /approved/eeg/manifests/analysis_cohort_592.csv \
  --exclusions /approved/eeg/manifests/excluded_missing_required_fields_3.csv \
  --original-config /approved/eeg/manifests/pipeline_config.json \
  --output /approved/local-eeg-stage --inventory-only

python research/eeg/audit_release.py \
  --release /approved/local-eeg-stage --raw-root /approved/eeg/raw \
  --exclusions /approved/eeg/manifests/excluded_missing_required_fields_3.csv \
  --output /approved/local-eeg-audit
```

Remove `--inventory-only` only in the validated original scientific environment. Unlike the research notebook, this adapter does not auto-install packages, upload checkpoints, compact packs, delete expanded participant outputs, or write interactive cloud status. The historical checkpoint-summary field named `published_pack_participant_count` refers to the local stage here (`remote_published: false`). The local approach needs extra authorized disk space; its output filenames are not a substitute for archived source identities or parity checks.

The tests use synthetic inputs and a stub EEG worker: local inventory, checkpoint handoff/signatures, resume/restore, original audit invalid-payload selection, and path/symlink protections. No study processing or historical numerical equivalence is inferred.

The staging guard rejects tracked folders, worktrees and symlink aliases. Empty sandbox-created Git placeholder directories are not a checkout by themselves. This only affects private output-location checks, not scientific processing. Adapted source hashes are in [the source manifest](../SOURCE_INTEGRITY.sha256).
