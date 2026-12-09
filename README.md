# AttenDx

## Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification

AttenDx studies whether resting-state EEG, T1-weighted structural MRI, and objective cognitive performance provide complementary signals for distinguishing ADHD from explicit NoDX in the Healthy Brain Network (HBN). The research software implements the frozen Attention-free Multimodal Fusion Network (AMFN) ensemble and exposes its outputs through a research-use web application.

## Dataset and cohort

HBN is a transdiagnostic research cohort. The analysis includes 390 matched participants with eligible original-source inputs across all three modalities. NoDX is the dataset's explicit no-assigned-diagnosis label, not a guarantee of absence of symptoms.

| Partition | ADHD | NoDX | Total |
| --- | ---: | ---: | ---: |
| Development | 266 | 44 | 310 |
| Historical evaluation | 69 | 11 | 80 |
| Total | 335 | 55 | 390 |

The eligible original-source development pool contained 323 participants. Thirteen were excluded under the documented severe EEG feature-missingness criterion (at least 20 of 37 features missing). This was a development-side quality rule, not an exclusion based on prediction errors. The historical cohort was not changed. No participant overlaps the final partitions.

## Research workflow

[Supplementary research workflow](docs/diagrams/research-workflow.svg): cohort assembly, modality-specific processing, nested fitting and evaluation.

### Resting-state EEG

The EEG preprocessing pipeline starts from original EEGLAB SET recordings at 500 Hz, with a HydroCel-129 montage and 128 active scalp channels. It uses PyPREP channel screening, Picard extended-Infomax ICA with ICLabel component handling, final 0.5–45 Hz filtering, resampling to 250 Hz, and protocol-based eyes-open/eyes-closed segmentation with residual quality checks. Welch spectra use four-second epochs with a two-second stride. The EEG classifier uses 37 eyes-closed features spanning regional absolute and relative powers and posterior alpha and aperiodic summaries.

The EEG classifier is a feature-based residual multilayer perceptron. Each member applies fitted initial scaling, median imputation, adds 37 missingness indicators, and applies final scaling (37 → 74). A linear skip (74 → 1) runs in parallel with a residual path (74 → 8, tanh, training-only dropout 0.40, then 8 → 1). For each member, add the linear skip to 0.25 times the tanh of the residual output, then apply the sigmoid. Average the eight member scores to obtain the EEG score.

### Structural MRI

For voxel-based morphometry, DeepMRIPrep 0.3.0 produces modulated, spatially warped gray matter smoothed at 8 mm (s8mwp1). The 113 × 137 × 113 grid at 1.5 mm spacing is sampled at stride two in each dimension, giving 224,181 voxel values. Each member learns a mean/variance mask, subtracts a metadata-based ridge prediction, and selects the 256 voxels with the largest absolute Welch statistics on its training data. The 256 selected residuals are standardized, clipped to [−6, 6], multiplied by 0.35, and combined with six standardized covariates for a 262-input class-balanced, regularized logistic regression. The covariates cover acquisition indicators, sex, scan age and its square, and log total intracranial volume.

A separate regularized logistic regression uses only the six covariates. Within each member, the MRI score blends 75% metadata-only and 25% voxel-plus-metadata; the eight blended scores are then averaged. Metadata dependence remains a potential source of confounding.

### Cognitive performance

The original-source research inputs include recorded ACE_SAAT outcomes from two 40-trial blocks (sustained and impulsive attention) and valid hit reaction times. The cognitive classifiers use five impulsive-condition features: sensitivity (d′), criterion, mean log reaction time, log standard deviation of log reaction time, and slow-response proportion. Empirical-Bayes priors, feature clipping, age normalization for SAAT features, and scaling are learned on training data. Age is not a direct behavioral classifier input.

The attention and executive-function classifier uses seven-input regularized discriminant analysis: five SAAT features and original NIH Toolbox Flanker and Card Sort scores. The attention-only classifier uses class-balanced, regularized logistic regression on the five SAAT features. Each classifier is averaged across its eight fitted members; the two resulting scores are then averaged.

### AMFN and evaluation

![Figure 1. AMFN — Multimodal Classification Architecture](public/assets/amfn-model-architecture.png)

AMFN combines the three modality scores by late fusion. It clips each score to [10⁻⁵, 1 − 10⁻⁵] before the weighted sum. The weights sum to one, with a minimum of 0.05 per modality, and are learned by minimizing class-balanced binary cross-entropy with shrinkage toward equal weights.

The weighted sum is standardized with frozen fusion-head parameters. The calibrator separately centers and scales that standardized score using parameters learned from held-out development predictions, then applies a positive-slope sigmoid. The frozen calibrated cutoff is `0.8233600276082677`. At exact equality, a fusion-head standardized score below `-0.5979124618052899` maps to NoDX; otherwise the case maps to ADHD.

Development performance uses two repeats of three stratified outer folds. Within each outer training partition, fusion is fitted on inner out-of-fold classifier scores and calibration and cutoff selection use predictions from four held-out calibration folds. Development scores and decision margins are averaged across each participant’s two outer-held-out predictions; labels use the sign of the averaged margin, not one global cutoff.

For historical evaluation, that training procedure is applied to the full development partition. The final ensemble has eight members (four stratified folds × two repeats), each fitted on three quarters of the development partition. The historical scores use all eight members and one frozen calibrated cutoff.

| Metric | Development OOF (n = 310) | Historical evaluation (n = 80) |
| --- | ---: | ---: |
| ROC-AUC | 74.45% | 79.31% |
| Average precision (ADHD positive) | 94.95% | 95.29% |
| Accuracy | 65.81% | 78.75% |
| Balanced accuracy | 69.64% | 80.04% |
| ADHD sensitivity | 64.29% | 78.26% |
| NoDX specificity | 75.00% | 81.82% |
| ADHD precision | 93.96% | 96.43% |
| ADHD F1 | 76.34% | 86.40% |
| NoDX F1 | 38.37% | 51.43% |
| Macro F1 | 57.36% | 68.91% |
| Negative predictive value | 25.78% | 37.50% |
| Matthews correlation coefficient (MCC) | 0.2785 | 0.4515 |
| Confusion counts (TP / TN / FP / FN) | 171 / 33 / 11 / 95 | 54 / 9 / 2 / 15 |

Average precision (AP) is computed with `average_precision_score`; it is not trapezoidal PR-AUC. Predicting ADHD for everyone would yield 85.81% development and 86.25% historical accuracy, but 50% balanced accuracy and zero specificity. Historical specificity is based on 11 NoDX participants.

**Scope:** Historical results informed model selection, so the retrospective cohort is not independent external validation. Class imbalance and possible demographic or acquisition confounding limit generalization. Outputs are research classifications, not diagnoses or individual clinical risk estimates. Browser tasks are experimental proxies and have not been established as equivalent to original HBN or NIH measurements.

## Scientific code and reproducibility

[`backend/amfn/`](backend/amfn/) contains the deployed inference implementation, including signal and image preprocessing, fitted-transform adapters, modality scoring and the frozen decision rule. Inference code alone does not reproduce the original training experiment. Reproducing the reported fit and evaluation also requires the exact final training and evaluation source, the authorized HBN inputs and participant split, the pinned dependencies and external processing assets, and the private fitted artifact and contract. The [research source index](research/README.md) maps dataset preparation, EEG, MRI, behavior, base fitting and fusion to tracked source-only adaptations and documents what remains restricted or missing. The exact final fusion snapshot is preserved separately. The [historical environment evidence](research/environment/README.md) and [archived numerical parity](research/verification/README.md) distinguish verified scoring and aggregates from a complete raw-data rerun. Participant data and fitted artifacts are not distributed in this repository.

## Application and deployment

![Figure 2. AttenDx — Layered System Architecture](docs/diagrams/system-architecture.svg)

The [web application](https://atten-dx.vercel.app/) supports consent-gated multimodal intake, authenticated recording uploads, standalone cognitive assessments, signed original-source cognitive PDF import, compatible History reuse, report views and PDFs. Assessment email notifications are enabled by default and can be disabled in Account Settings. Standard authorized multimodal delivery includes both canonical assessment PDFs and a secure View Report link; standalone cognitive delivery includes the cognitive PDF. The independent worker also handles delay and failure notices, document retries and secure-link fallback where required. Saved reports used in demonstrations illustrate application behavior; they are not additional validation cases.

React/Vite runs on Vercel; the Node API gateway connects to FastAPI in a private Hugging Face Space. The cloud implementation uses Turso, private artifact storage, a scientific worker and ZeroGPU dispatch for supported MRI processing. Gmail supports a separate report-notification worker. [Amoeba](docs/amoeba.md) handles navigation and general research explanations, with a separate local path for saved-report questions; general AI chat uses Groq and does not perform scientific inference. See [release verification](docs/release-verification.md) for deployed revisions.

### Repository map

| Path | Purpose |
| --- | --- |
| [`research/`](research/README.md) | Source lineage, private input contracts, original and adapted scientific source, environment evidence and numerical verification |
| [`src/`](src/) and [`public/`](public/) | React application, Research Brief and shared presentation assets |
| [`api/`](api/) and [`server/`](server/) | Vercel gateway and service adapters |
| [`backend/`](backend/) | FastAPI services, persistence, frozen inference and tests |
| [`deployment/`](deployment/) and [`scripts/`](scripts/) | Deployment overlays, guarded release tooling and verification scripts |
| [`docs/`](docs/) | Application documentation and the [figure catalog](docs/diagrams/EXPORTS.md) |

### Local development

Use Node.js 22 or 24 and Python 3.11. Install frontend and backend dependencies from the checked-in manifests:

```sh
npm ci
cp .env.example .env
cp backend/.env.example backend/.env
python -m pip install -r backend/requirements.txt
```

Configure server-only settings in `backend/.env`; leave the Vercel gateway disabled for local development. In one shell, run `uvicorn main:app --host 127.0.0.1 --port 8002` from `backend/`. From the repository root run `npm run dev -- --host 127.0.0.1 --port 5173` in another shell. Check the frontend with `npm test` and `npm run build`.

Full scientific execution also needs the separate environment in [backend/amfn/requirements.txt](backend/amfn/requirements.txt), the pinned DeepMRIPrep resources, and the authorized model artifact and contract. The restricted data, fitted binaries, signing material and private reports do not belong in Git. See [deployment notes](DEPLOYMENT.md) and the [private Space overlay runbook](deployment/huggingface-overrides/README.md) for provisioning and rollback. Verify the active provider revision and rollback target before using historical commands or release IDs.

## References

- Alexander et al., [Healthy Brain Network research resource](https://doi.org/10.1038/sdata.2017.181), 2017.
- Pion-Tonachini, Kreutz-Delgado and Makeig, [ICLabel](https://pubmed.ncbi.nlm.nih.gov/31103785/), 2019.
- Fisch et al., [DeepMRIPrep: structural MRI preprocessing](https://www.nature.com/articles/s43588-026-00953-7), 2026.
