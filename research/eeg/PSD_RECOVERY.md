# Recovery of the archived EEG spectral outputs

This optional path reproduces the recorded PSD-only repair; it is not a
preprocessing pass and does not train a model. The original notebook used it
on saved 250 Hz, four-second cleaned epochs when a prior audit identified
exactly one issue: the saved PSD did not match a fresh Welch calculation.
Rows with another issue, or with that issue plus another one, are not repaired.
Missing or failed records are not manufactured.

## Order and private inputs

1. Produce the read-only audit for the release to be repaired. The audit folder
   must contain `packed_but_invalid_participants.csv` with
   `participant_id`, `diagnosis`, `format` and `audit_issues`. The optional
   `participant_audit_592.csv` supplies the separate `FAILED_RETRYABLE` list.
   Do not use audit output from a different dataset release.
2. Recover PSDs in a fresh, private output folder, using the matching input
   release's `chunks/participants_*.hbnpack` and
   `reports/participant_features.csv`.
3. Only after reviewing the private recovery results, stage the local merge.
   Keep the immutable original release available: an untouched pack remains
   a read-only link to it. Affected packs are rewritten to independent files.

```sh
python research/eeg/recover_from_audit.py \
  --release-root /private/preprocessed-original \
  --audit-dir /private/original-audit \
  --output-root /private/recovery-output

python research/eeg/merge_psd_recovery.py \
  --source-release /private/preprocessed-original \
  --recovery-root /private/recovery-output \
  --stage /private/recovered-stage \
  --dataset-handle 'the-original-private-release-identifier'
```

The merge CLI is the recorded 91-case release and refuses another recovered
count. Inputs are read-only and are never reused as outputs. Both programs
refuse an existing or overlapping output directory or a path that resolves
inside the repository; never publish their private outputs or logs. These
commands do not set up credentials, upload archives, or modify a live
deployment. Use the same NumPy (2+ for `trapezoid`), pandas, SciPy and FOOOF
environment as the original release where exact numerical reproduction
matters. As in the recovered code, absence of FOOOF leaves the optional fitted
spectral features missing; that is not necessarily equivalent to the
historical output.

## Guards and output contracts

The recovery verifies each of the nine declared participant members against
its stored SHA-256 before looking at provenance or PSDs. Processing version,
participant metadata, terminal QC status, sampling/filter/notch, unit,
reference and cleaning provenance, channel lists, epoch structure, and old
PSD integrity are checked in the original order. SET uses its mapped measured
channels; MAT retains anonymous-channel, unknown-unit, exploratory-only
handling. Condition usability, equal weighting of usable cycle means,
regional coverage, and original posterior/paired-reactivity rules come
from `recover_spectra.py`.

- Recovery writes `overrides/<ID>/{psd.npz,features.json,recovery.json}` for
  successful cases only and the original-shaped `reports/psd_recovery_results.csv`.
  The optional retry report is `reports/failed_retryable_for_second_pass.csv`.
  `reports/participant_features_recovered.csv` is the preview in original row
  order, with touched rows marked by `psd_recovery_applied`; it is not the
  canonical merged table.
- An absent condition is stored as the original empty mean PSD rather than
  a fabricated measure. The NPZ retains `freqs_hz`, `epoch_psd`,
  `conditions`, `cycles`, `offsets_s`, `EO_mean_psd` and `EC_mean_psd`.
- The stage replaces only `psd.npz` and `features.json` for each recovered
  participant and refreshes their manifest checksums and byte sizes. It checks
  ZIP CRCs, compression, checksums, unchanged-member metadata, manifest and
  participant order, and duplicate IDs/paths. Cleaned epochs and unrelated
  participant data are not overwritten. The stage updates
  `reports/participant_features.csv` in original row order (as in the
  source, append an existing packed participant only if its table row was
  missing), and retains untouched values, original column order and
  first-seen ordering for new fields. Reports include
  `recovered_psd_participants.csv` and `psd_recovery_merge_summary.json`.

## Provenance and checks

Recovered from the owner-provided original EEG preprocessing notebook
(SHA-256 `e9cffbf6c0901b040aff01a129790f320e5fc0077add27a0fcfbefb270fe5aeb`).
Cell indices below are zero-based.

| Script | Original cell SHA-256 | Adapted script SHA-256 |
| --- | --- | --- |
| `recover_from_audit.py`, cell 2 | `fc0d4e0ed7424a0c8db9b8583ee2be83e81c3a448bd87dbe24c3b421d705fcb8` | `3ea4a8cf5c933355f43d35bda14b96d57cff035df68a8318ecf471f4d9f325fd` |
| `merge_psd_recovery.py`, cell 7 | `8a127530103941a2d8a22643069bc9b53984cce4ff08cb3321887cf8b256c746` | `68c051c22fa4feff648fdc998479706f02452c33be7dde0d91d1b1731949b659` |

Cell 2's `integrate` and `rebuild_features` ASTs match the existing
`recover_spectra.py` and are reused unchanged. Cell 2's operational loop,
checks, override schemas and result logic were moved behind an explicit CLI.
Selection also rejects duplicate or unsafe identifiers. The preview
preallocates new columns in the same iteration order and assigns nonnumeric
values without dtype coercion errors. It reports incomplete recovery through
the exit status rather than printing a second identifiable failure table.
Cell 7's local steps (restore, validate through final inventory, rewrite and
report) were kept; upload/status/credential code and in-place/resume staging
were removed. Archive member metadata are additionally compared immediately
before replacing a staged pack. The historical 91 count stays fixed in the
CLI; the callable accepts a smaller count for synthetic tests. The report's
dataset identifier is supplied explicitly instead of embedding an account
handle. No notebook outputs or participant lists are included in the source.

The archived cell outputs record 91 PSD-only cases recovered (20 SET, 71
exploratory MAT), 15 separate retryable failures, and 182 file replacements
across 15 affected packs. The original and final packed counts and final
feature-table count were 577. These are historical notebook observations,
not a new replay or an artifact checksum confirmation.

Run `python research/eeg/test_psd_recovery.py` for four synthetic tests of
case selection, SET/MAT reconstruction, empty condition arrays, unchanged
members and original row order, hash and non-PSD provenance refusal, and
private-output guarding. The private full dataset was not opened or rebuilt
for these tests.
