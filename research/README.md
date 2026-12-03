# Research source and reproducibility

AttenDx implements the frozen AMFN Model 3 model described in **Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification**. This repository documents the research workflow and deploys a fixed model. It is not a self-contained training release.

## What is in Git

| Responsibility | Tracked implementation |
| --- | --- |
| EEG preprocessing and spectral features | [EEG preprocessing](../backend/amfn/eeg_v8.py) |
| MRI preprocessing and voxel-based morphometry | [MRI preprocessing](../backend/amfn/mri_vbm.py) |
| Frozen EEG, MRI and cognitive scoring | [Modality inference](../backend/amfn/branches.py), [fitted model components](../backend/amfn/fitted.py) |
| Artifact loading, inference pipeline and reporting handoff | [Multimodal classifier](../backend/amfn/model.py), [pipeline](../backend/amfn/pipeline.py) |
| Runtime environment and packaging | [Backend requirements](../backend/requirements.txt), [scientific runtime requirements](../backend/amfn/requirements.txt), [web package manifest](../package.json), [release verification](../docs/release-verification.md) |

The labels above describe responsibility, not new import paths. Preserve the internal module names: pipeline imports, guarded deployment fingerprints and deserialization of fitted estimators depend on them. The runtime package manifest is not a research environment lockfile.

## Recovered historical sources (restricted)

These are evidence of the actual research implementation, not reconstructed examples. The original notebooks and archives remain restricted. A verified [source-only snapshot of the final fusion stage](fusion/README.md) is included for inspection; its restricted parent inputs are not. Notebook cell numbers below are zero-based.

| Research stage | Original source recovered | Verification and remaining boundary |
| --- | --- | --- |
| EEG: raw SET, screening, ICA, filtering, segmentation, Welch and feature tables | Original EEG preprocessing notebook and archived preprocessing source bundle | Notebook contains the original spectral pipeline and recovery passes. Archived variants and partial recoveries are not interchangeable. Notebook source and outputs include restricted identifiers; the authorized data release, preprocessing configuration and resulting table have to be matched before rerunning. |
| MRI: T1 selection, normalized modulated gray matter, voxel sampling and training | Original DeepMRIPrep preprocessing notebook, cells 8–17; selected stable voxel-based research source, combined notebook cell 26 | Dedicated training source and the notebook cell are byte-identical. The upstream run recorded DeepMRIPrep 0.3.0; exact upstream weights/template digests and a portable environment lock are not established here. |
| Behavior: original SAAT processing, normalization, NIH integration and classifier fitting | Original SAAT extraction notebook; selected strict-cohort behavioral research source, combined notebook cell 30 | Dedicated training source and its combined notebook cell are byte-identical. Original SAAT and NIH data access is required; browser task estimates cannot substitute for those measurements. |
| Matched dataset, fold-local transforms and base fits | Original base training archive member `TRAINING_SOURCE.py`; combined notebook cell 31 | Archive checksum matches the research record and all entries pass ZIP CRC checks. The source and notebook cell agree except for trailing line endings. This source contains restricted cohort-related literals and requires approved participant inputs and split manifests. |
| Repeated ensemble fitting, OOF fusion, calibration, threshold selection, evaluation and export | Original final fusion archive member `ULTIMATE_FUSION_SOURCE.py`; combined notebook cell 34 | Archive checksum matches the research record, all entries pass ZIP CRC checks, and the source is byte-identical to the notebook cell and parses as Python. It loads the original base-training source from its upstream archive. Neither archive was executed or unpickled during this review. |

## Execution order and input/output contracts

1. In an approved workspace, acquire the correct Healthy Brain Network release under its applicable terms. HBN's [official data portal](https://data.healthybrainnetwork.org/) requires a data use agreement for phenotypic access. Assemble the matched original-source cohort from participant linkage, ADHD/explicit NoDX eligibility, modality availability and recorded QC. Keep approved partition and fold manifests private. Of 323 originally eligible development participants, 13 were excluded by the documented severe EEG feature-missingness rule; the frozen partitions are 310 development (266 ADHD, 44 NoDX) and 80 historical evaluation (69 ADHD, 11 NoDX).
2. Produce the modality tables and imaging representations from the authorized sources: EEGLAB SET to 37 eyes-closed spectral features; selected T1 NIfTI through DeepMRIPrep to normalized smoothed gray matter, stride-two voxel samples and six recorded acquisition/demographic covariates; and original trial-level SAAT outcomes/reaction times plus original NIH Flanker and Card Sort scores. Join by participant key inside the restricted workspace, never in a shared example.
3. Fit all learned preprocessing, nuisance/feature selection, base classifiers and score fusion inside their training partitions. Generate held-out development outputs, then fit eight members in the documented repeated four-fold final procedure. Calibrate and select the cut point from development scores. Do not conflate six outer development evaluations with eight fitted final members.
4. Score the preserved historical cohort with the final fit. The archived historical comparison informed overall model selection, so do not interpret it as independent external validation. Compare only aggregate outputs to the reference results in the [project README](../README.md). Keep fold memberships, per-participant scores, output notebooks, cache files and model archives in approved private storage.
5. Keep original source provenance when building a portable research release. Verify checksums and sanitize identifiable example inputs and paths into restricted storage, document every source adaptation, capture exact dependencies, seeds, configuration and artifact lineage, and check parity before declaring reproducibility. Do not copy the whole master record or load an untrusted serialized artifact. For deployment, use the existing guarded release process instead of retraining.

## Sharing limits

Share the application source only with authorized collaborators, and only after reviewing tracked files and reachable history, third-party code and pretrained resource terms separately from HBN access terms. The [DeepMRIPrep upstream repository](https://github.com/wwu-mmll/deepmriprep) lists an MIT code license; check the exact deployed dependency and template/weight terms before redistribution. Access to Git does not convey any dataset or model redistribution rights, and this guide grants no license. Private reports, credentials, participant-level data, raw notebooks, restricted archives and fitted artifacts are not intended for sharing. A complete sanitized source-only research bundle, approved data access, pinned research dependencies and an end-to-end reproduction check are still required before claiming complete reproducibility.
