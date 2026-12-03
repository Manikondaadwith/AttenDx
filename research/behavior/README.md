# Original-source behavioral research

`train_original_behavioral_study.py` adapts the recovered original strict-cohort
behavioral study. It contains the original ACE SAAT extraction
(`raw_extract`), condition/schema checks, NIH score joins, empirical Bayesian
psychometric feature fitting, and the study's classifier and evaluation
functions. It is the behavioral study and source for its derived feature
tables, not a substitute for the selected multimodal fusion or frozen
deployment fit. Some historical comparison branches retained in the code do
not form part of the selected model.

## Authorized inputs and outputs

Use a private input tree with the release files and role-specific directories
expected by the original study:

- `ACE_SAAT.csv`, `NIH_Scores_R11.csv`, and the age TSV
  `study-HBN_desc-participants.tsv`.
- The original EEG eligibility/features roster `participant_features.csv`,
  frozen population split `FROZEN_544_DEV_TEST_SPLIT.csv`, and recovered
  `FUSION_OUTER_FOLDS.csv`.
- The original optional expansion inputs only if authorized and used in the
  recovered run. The script intentionally leaves its original optional
  external-roster and task inventory rules in place.
- A separate, restricted CSV with a `participant_id` column giving the exact
  frozen EEG QC exclusion set. The program checks the 13 distinct normalized
  values against their SHA-256 digest before it loads the study.

The discovery options and internal dataset markers are historical provenance;
consult the code for the two paths needing their original directory-name
selectors. The original checksum, cohort and fold assertions still apply.
No alternate cohort, guessed task field, browser proxy or made-up exclusion
manifest can recreate this run.

The source imports NumPy, pandas, SciPy, scikit-learn, joblib, threadpoolctl
and PyTorch. CatBoost and TabPFN are optional, as in the recovered source.
Do not assume version compatibility or reproducibility merely because the
script parses. Use the original environment for a separately authorized full
replay. For help and a small synthetic check without fitting models:

```sh
python research/behavior/train_original_behavioral_study.py --help
python research/behavior/test_behavior_source.py
```

For an authorized investigation only, pass the private locations with
`--input-root`, `--eeg-qc-manifest` and `--output-root`. The script preserves
the original full study behavior, including its descriptive retrospective
evaluation after fitting. It is not a smoke test. Outputs include participant
identifiers, source measurements, splits, scores, models and an archive.
The script refuses an output root inside the checkout, including a symlink
that resolves there. Keep outputs private and never publish them.

## Provenance and adaptation

| Source | SHA-256 |
| --- | --- |
| Recovered `HBN_BEHAVIOR_STRICT310_FINAL_ONE_CELL.py` (matching code cell 30, zero-based, of the recovered analysis notebook) | `038e205fa73fbcb48657a3f480b91ca47726e5d57b4e235881ae9708fa428a07` |
| Repository `train_original_behavioral_study.py` | `69bbe788d17f2cfd4ca9f27f31bf33302e6d25e0d65bea6ccc7228ea2b9b0860` |

Replaced Kaggle input/working roots with required CLI paths; the recovered
fold search now scans those same explicit input and working roles. The output
root is resolved and checked against the checkout before opening any inputs. Replaced
the in-code exclusion roster with a required checksum-validated private CSV.
Removed the IPython cell-history export; the versioned source is authoritative
and no notebook history is propagated into outputs. These are the only source
adaptations beyond import housekeeping and CLI checks. AST comparison verified
all 37 original top-level function/class definitions were unchanged. Static
and synthetic checks do not reproduce the historical metrics.

The older behavior notebook titled as SAAT training was not used: its single
cell reads NIH scores only and contains a compressed cohort payload. It is not
original SAAT extraction code and is not bundled here.
