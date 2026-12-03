# Dataset preparation and private manifests

Use the original study release under the applicable [Healthy Brain Network data-use agreement](https://data.healthybrainnetwork.org/). Keep all participant identifiers, paths, target labels, transformed feature rows, reports, and calibration artifacts outside Git. This folder documents the lineage and validates the structure of already-authorized manifests; it does not recreate the participant roster or infer new labels.

The archived upstream EEG cohort (592 scheduled processing inputs) was not the final modeling population. Final matching used the original SET eyes-closed feature extract and the authorized split, with the original NIH/SAAT and structural MRI inputs joined by participant. The original matched cohort was 403 (323 development and 80 historical). Thirteen development participants met the recorded severe EEG feature-missingness rule; the pipeline applied those known exclusions consistently to all modalities before fitting. The final split is 310 development (266 ADHD, 44 NoDX) and 80 historical (69 ADHD, 11 NoDX). NoDX is an explicit label, not an assumed negative based on missing phenotype. Historical data have zero overlap with development and were not used to fit model parameters, but historical comparisons influenced model selection. This is not independent external validation.

## Private inputs

| File or table | Required columns / content |
| --- | --- |
| Final development and historical rosters from the original base or ultimate archive | `participant_id,target`, where ADHD = 1 and explicit NoDX = 0 |
| Archived outer development folds | `participant_id,target,repeat,outer_fold`; two repeats, three folds each |
| Authorized severe EEG exclusions | `participant_id` (optional to the validator, mandatory when reconstructing the original selection) |
| Upstream raw EEG inventory and feature release | Original validated SET/FDT and channels sidecar; published feature table, including EC validity, diagnostics, 37 model columns, and coverage/version metadata |
| MRI and cognitive joins | Approved MRI acquisition/provenance and feature cache, original SAAT/NIH tables, and established transforms; see modality guides |
| Historical fitted and score artifacts | Leave restricted; no reports, models, NPZ caches, rosters or score tables ship in Git |

```sh
python research/data_preparation/verify_manifests.py \
  --development /approved/private/development.csv \
  --historical /approved/private/historical.csv \
  --folds /approved/private/folds.csv \
  --excluded /approved/private/eeg-exclusions.csv
```

The checker is read-only, emits aggregate counts, and fails closed for overlapping cohorts, mislabeled fold rows, missing/duplicate IDs, absent classes or incorrect coverage. A pass confirms structural consistency, not that the records are the archived participants or that the folds were re-derived. The guarded research training source still checks archived identity and lineage.
