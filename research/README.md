# Research source and reproducibility

AttenDx implements the frozen AMFN Model 3 model described in **Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification**. This repository documents the research workflow and deploys a fixed model. It is not a self-contained training release. See the [approved model architecture](../public/assets/amfn-model-architecture.png) for the frozen EEG, MRI, and cognitive score paths and their late fusion. The [software system architecture](../docs/diagrams/system-architecture.svg) is a separate figure.

## What is in Git

| Responsibility | Tracked implementation |
| --- | --- |
| EEG preprocessing and spectral features | [EEG preprocessing](../backend/amfn/eeg_v8.py) |
| MRI preprocessing and voxel-based morphometry | [MRI preprocessing](../backend/amfn/mri_vbm.py) |
| Frozen EEG, MRI and cognitive scoring | [Modality inference](../backend/amfn/branches.py), [fitted model components](../backend/amfn/fitted.py) |
| Artifact loading, inference pipeline and reporting handoff | [Multimodal classifier](../backend/amfn/model.py), [pipeline](../backend/amfn/pipeline.py) |
| Runtime environment and packaging | [Backend requirements](../backend/requirements.txt), [scientific runtime requirements](../backend/amfn/requirements.txt), [web package manifest](../package.json), [release verification](../docs/release-verification.md) |

The labels above describe responsibility, not new import paths. Preserve the internal module names: pipeline imports, guarded deployment fingerprints and deserialization of fitted estimators depend on them. The runtime package manifest is not a research environment lockfile.

## Source-only research release

The original restricted notebooks and archives are preserved outside Git. These source-derived adaptations make former notebook inputs explicit and keep private paths, measurements, and roster values in the authorized research workspace. They are not a new implementation of the model. The component guides record original and adapted checksums and describe the exact changes.

| Stage | Recovered source and local entry points |
| --- | --- |
| Dataset preparation | [Dataset lineage and private manifest checks](data_preparation/README.md). The manifest checker validates structure, not identity from scratch. |
| EEG | [Original resting-state preprocessing and fit definitions](eeg/README.md), [batch discovery, checkpoint and audit](eeg/BATCH_PREPROCESSING.md), and [PSD-only recovery and canonical merge](eeg/PSD_RECOVERY.md). |
| Structural MRI | [Original acquisition QC, DeepMRIPrep runner, and final VBM member primitives](mri/README.md). A later Stable-VBM comparison is not the frozen branch. |
| Cognition and behavior | [Original ACE SAAT extraction, NIH joins, psychometrics, and strict-cohort research source](behavior/README.md). An older notebook contained an embedded roster and was not the original SAAT extraction. |
| Base training | [Adapted archived base-training source and config schema](base/README.md). |
| Fusion, calibration, and evaluation | [Byte-identical archived final source plus a separate portable execution adaptation](fusion/README.md). |

See [SOURCE_INTEGRITY.sha256](SOURCE_INTEGRITY.sha256) for the tracked source-only package. The exact archived final fusion snapshot remains an archival listing, not a safe default execution command. Use the adapted entry points with the documented private inputs.

Keep the input and output trees outside the checkout. Never commit participant rows, credentials, recordings, report PDFs, split memberships, individual predictions, caches or fitted artifacts. Use synthetic records only for the documented smoke checks.

## Execution order and input/output contracts

1. In an approved workspace, acquire the correct Healthy Brain Network release under its applicable terms. HBN's [official data portal](https://data.healthybrainnetwork.org/) requires a data use agreement for phenotypic access. Assemble the matched original-source cohort from participant linkage, ADHD/explicit NoDX eligibility, modality availability and recorded QC. Keep approved partition and fold manifests private. Of 323 originally eligible development participants, 13 were excluded by the documented severe EEG feature-missingness rule; the frozen partitions are 310 development (266 ADHD, 44 NoDX) and 80 historical evaluation (69 ADHD, 11 NoDX).
2. Produce the modality tables and imaging representations from the authorized sources: EEGLAB SET to 37 eyes-closed spectral features; selected T1 NIfTI through DeepMRIPrep to normalized smoothed gray matter, stride-two voxel samples and six recorded acquisition/demographic covariates; and original trial-level SAAT outcomes/reaction times plus original NIH Flanker and Card Sort scores. Join by participant key inside the restricted workspace, never in a shared example.
3. Fit all learned preprocessing, nuisance/feature selection, base classifiers and score fusion inside their training partitions. Generate held-out development outputs, then fit eight members in the documented repeated four-fold final procedure. Calibrate and select the cut point from development scores. Do not conflate six outer development evaluations with eight fitted final members.
4. Score the preserved historical cohort with the final fit. The archived historical comparison informed overall model selection, so do not interpret it as independent external validation. Compare only aggregate outputs to the reference results in the [project README](../README.md). Keep fold memberships, per-participant scores, output notebooks, cache files and model archives in approved private storage.
5. Keep original source provenance when building a portable research release. Verify checksums and sanitize identifiable example inputs and paths into restricted storage, document every source adaptation, capture exact dependencies, seeds, configuration and artifact lineage, and check parity before declaring reproducibility. Do not copy the whole master record or load an untrusted serialized artifact. For deployment, use the existing guarded release process instead of retraining.

## Historical environment and numerical verification

- [Historical research-environment evidence](environment/README.md) distinguishes observed package versions, scoped constraints, authorized cache fingerprints, and missing exact runtime details.
- [Archived numerical verification](verification/README.md) replays historical fusion decisions and measures, recomputes development metrics from archived out-of-fold predictions, and compares frozen behavioral transformations. The MRI voxel scoring check is explicitly synthetic. This does not refit or replace the frozen model, or reproduce the raw EEG/MRI pipelines from the original participant recordings.

## Sharing limits

Share the application source only with authorized collaborators, and only after reviewing tracked files and reachable history, third-party code and pretrained resource terms separately from HBN access terms. The [DeepMRIPrep upstream repository](https://github.com/wwu-mmll/deepmriprep) lists an MIT code license; check the exact deployed dependency and template/weight terms before redistribution. Access to Git does not convey any dataset or model redistribution rights, and this guide grants no license. Private reports, credentials, participant-level data, raw notebooks, restricted archives and fitted artifacts are not intended for sharing. Approved data and original manifests, exact reference resources, a pinned historical research environment, and an end-to-end parity check are still required before claiming complete reproducibility. No raw-cohort reproduction was run. The documented archived-data parity check uses original authorized intermediate inputs and exposes only aggregate findings.
