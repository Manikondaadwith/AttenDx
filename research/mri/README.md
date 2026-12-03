# Structural MRI research source

This directory contains a share-safe adaptation of the recovered MRI workflow for **Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification**. It is separate from the serving backend and not a replacement for the frozen AMFN Model 3 artifact.

## Upstream acquisition selection and preprocessing

`preprocess.py` converts the relevant source-only cells of the original MRI preprocessing notebook into one explicit command. It retains the acquisition inventory, QC joins, acquisition/run priorities, batch size of 8, original DeepMRIPrep 0.3.0 VBM call (`outputs="vbm"`, `dir_format="sub"`, `no_gpu=False`), and batch/retry logic. Notebook installation, smoke/diagnostic cells, outputs and the private original cohort construction are not included. The authorized 592-participant upstream manifest must already exist. This **592-participant upstream selection is not the final 390-participant modeling cohort**.

Use the pinned MRI runtime documented in [backend/amfn/requirements.txt](../../backend/amfn/requirements.txt), an authorized CUDA environment, and external inputs:

```sh
python research/mri/preprocess.py \
  --dataset-root /private/hbn-mri \
  --cohort-csv /private/authorized-analysis-cohort-592.csv \
  --qc-tsv /private/authorized-t1-qc.tsv \
  --out /private/attendx-mri-work
```

The dataset root supplies the original `participants` and/or `participants_additions` trees. The cohort CSV and QC TSV retain their original column names. All generated files, logs, diagnostics and retry CSVs are private and must remain outside Git.

## Final modeling branch

`training.py` supplies the exact numerical VBM fitting and prediction primitives of the recovered final fusion base cell, plus the finalized MRI member adapter:

1. Load authorized `s8mwp1` normalized gray matter files against the reference affine, sample the 113 × 137 × 113 grid with stride 2 and flatten to 224,181 values.
2. Prepare the six external demographic/acquisition inputs in `META_COLUMNS` order. The caller provides verified age, squared age, sex indicator, acquisition/site indicators and log intracranial volume. No estimate is invented if a mapped input is missing.
3. Construct `FrozenSplit.from_files()` with the final 310 development and 80 historical roster CSVs (columns `participant_id,target`), the original 109 locked identifiers and 13 exclusion identifiers (one per line in separate text files). The loader checks exact archived fingerprints and counts. No membership data are distributed.
4. `fit_mri_member(X, Z, y, participant_ids=..., split=...)` accepts the original training split only. Supply each fold through the orchestration and fold manifests documented at the research root; this module is not an alternative split generator.
5. `predict_mri_member(...)` accepts held-out data only, keeping the original blend `0.75 × metadata-only + 0.25 × joint VBM` within a fitted member. AMFN's fusion stage handles the eight-member averaging and all subsequent calibration and decision logic.

The fitted mask, ridge nuisance adjustment, Welch ranking, top 256 selection, scaler/clipping, 0.35 image weighting and regularized logistic regressions are unchanged. The upstream four-method study establishes the VBM lineage; the later comparative Stable-VBM experiment is not the deployed branch and is not presented as its source. No cached image, classifier, participant-level prediction, or private log is included.

## Provenance and verification

[Original and adapted fingerprints](provenance.txt) document exact archived cell sources and the released adaptation. Targeted static inspection and synthetic numeric checks were performed without running DeepMRIPrep, loading participant measurements or fitting on archived participants. Full reproduction requires authorized manifests, acquired images, pinned reference affine, dependencies and the original fold assignments. Historical scoring is retrospective; it is not external validation.
