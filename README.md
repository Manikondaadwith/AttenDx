# AttenDx: multimodal ADHD-pattern classification

AttenDx studies whether resting-state EEG, T1-weighted structural MRI, and objective cognitive performance provide complementary signals for distinguishing ADHD from explicit NoDX in the Healthy Brain Network (HBN). The research software implements the frozen AMFN Model 3 ensemble and exposes its outputs through a research-use web application. The output is a model classification, not a clinical diagnosis.

## Dataset and cohort

HBN is a transdiagnostic research cohort. The analysis includes 390 matched participants with eligible original-source inputs across all three modalities. NoDX is the dataset's explicit no-assigned-diagnosis label, not a guarantee of absence of symptoms.

| Partition | ADHD | NoDX | Total |
| --- | ---: | ---: | ---: |
| Development | 266 | 44 | 310 |
| Historical evaluation | 69 | 11 | 80 |
| Total | 335 | 55 | 390 |

The eligible original-source development pool contained 323 participants. Thirteen were excluded under the documented severe EEG feature-missingness criterion (at least 20 of 37 features missing). This was a development-side quality rule, not an exclusion based on prediction errors. The historical cohort was not changed. No participant overlaps the final partitions. The historical evaluation was revisited during experimentation and influenced the final recipe choice; it is not an independent external validation.

## Research workflow

![Research workflow from matched HBN inputs through development and historical evaluation](docs/diagrams/research-workflow.svg)

### Resting-state EEG

The EEG preprocessing pipeline starts from original EEGLAB SET recordings at 500 Hz, with a HydroCel-129 montage and 128 active scalp channels. It uses PyPREP channel screening, Picard extended-Infomax ICA with ICLabel component handling, final 0.5–45 Hz filtering, resampling to 250 Hz, and protocol-based eyes-open/eyes-closed segmentation with residual quality checks. Welch spectra use four-second epochs with a two-second stride. The EEG classifier uses 37 eyes-closed features spanning regional absolute and relative powers and posterior alpha and aperiodic summaries.

Each fitted member uses training-fitted median imputation, scaling and missingness indicators (37 → 74). The 74 inputs feed a linear skip (74 → 1) and a residual path (74 → 8, tanh, training-only dropout 0.40, then 8 → 1). The score is the sigmoid of the skip logit plus 0.25 times the tanh of the residual output. This is a feature-level classifier.

### Structural MRI

DeepMRIPrep 0.3.0 produces modulated, spatially warped gray matter smoothed at 8 mm (s8mwp1). The 113 × 137 × 113 grid at 1.5 mm spacing is sampled at stride two in each dimension, giving 224,181 voxel values. Each member learns a mean/variance mask, subtracts a metadata-based ridge prediction, and selects the 256 voxels with the largest absolute Welch statistics on its training data. The selected residuals are scaled with saved parameters and combined with six covariates for a balanced logistic regression. The covariates cover acquisition indicators, sex, scan age and its square, and log total intracranial volume.

A second logistic regression uses metadata alone. The MRI branch score is 75% metadata-only and 25% joint voxel-plus-metadata. The preprocessing uses a neural tool, but the MRI classifier is logistic regression. The metadata contribution remains a potential source of confounding.

### Cognitive performance

The original-source research inputs include recorded ACE_SAAT outcomes from two 40-trial blocks (sustained and impulsive attention) and valid hit reaction times. The cognitive classifiers use five impulsive-condition features: sensitivity (d′), criterion, mean and variability of log reaction time, and slow-response proportion. Empirical-Bayes priors, age normalization for SAAT features, and feature scaling are learned on training data. Age is not a direct behavioral classifier input.

The attention and executive-function classifier uses regularized discriminant analysis with the five features plus original NIH7 Flanker and Card Sort scores. The attention-only classifier uses balanced logistic regression on the five SAAT features alone. Each branch is first averaged over the eight fitted members; the two resulting behavior scores are then averaged. Browser tasks are experimental proxy inputs and have not been established as equivalent to the original HBN or NIH measurements.

### AMFN Model 3 and evaluation

![AMFN Model 3 modality classifiers and score fusion](docs/diagrams/model-architecture.svg)

AMFN Model 3 is an eight-member ensemble. The member fits come from repeated stratified development-only fitting. Scores are averaged within each branch, then the EEG, MRI and pooled behavioral scores are combined. Learned weights sum to one and are bounded below by 0.05; the fit uses class-balanced binary cross-entropy and a shrinkage penalty toward equal weights. The actual weights are stored in the frozen artifact.

The fused score is standardized with frozen parameters, then mapped through a positive-slope sigmoid. The archived calibrated threshold is `0.8233600276082677`, corresponding to a raw standardized cutoff of `-0.5979124618052899`. If the calibrated score exactly equals the threshold, the raw standardized score resolves the tie: a value below the raw cutoff maps to NoDX; otherwise the case maps to ADHD. This score is not a clinical probability.

Development metrics come from two repeats of three outer held-out folds; member fitting, nuisance adjustments, score transformations, calibration and cutoff selection stay within the applicable development training partitions. Development labels use the averaged held-out decision margins. Historical evaluation uses the final eight-member ensemble with its single frozen cutoff. The historical result describes the fixed model on that retrospective cohort.

| Metric | Development OOF (n = 310) | Historical evaluation (n = 80) |
| --- | ---: | ---: |
| ROC-AUC | 74.45% | 79.31% |
| Average precision | 94.95% | 95.29% |
| Accuracy | 65.81% | 78.75% |
| Balanced accuracy | 69.64% | 80.04% |
| ADHD sensitivity | 64.29% | 78.26% |
| NoDX specificity | 75.00% | 81.82% |
| ADHD precision | 93.96% | 96.43% |
| ADHD F1 | 76.34% | 86.40% |
| NoDX F1 | 38.37% | 51.43% |
| Macro F1 | 57.36% | 68.91% |
| Negative predictive value | 25.78% | 37.50% |
| Confusion counts (TP / TN / FP / FN) | 171 / 33 / 11 / 95 | 54 / 9 / 2 / 15 |

Predicting ADHD for everyone would yield 85.81% development and 86.25% historical accuracy, but 50% balanced accuracy and zero specificity. Historical specificity is based on 11 NoDX participants. The cohort imbalance, retrospective recipe selection, and potential acquisition and demographic confounding limit generalization. The evaluation does not establish clinical utility or equivalence between original-source and browser-proxy inputs.

## Application and deployment

![Layered AttenDx system architecture](docs/diagrams/system-architecture.svg)

The [web application](https://atten-dx.vercel.app/) supports consent-gated multimodal intake, authenticated recording uploads, standalone cognitive assessments, signed original-source cognitive PDF import, compatible History reuse, report views and PDFs. Report notifications follow account preferences and authorization rules. Saved reports used in demonstrations illustrate application behavior; they are not additional validation cases.

React/Vite runs on Vercel; the Node API gateway connects to FastAPI in a private Hugging Face Space. The cloud implementation uses Turso, private artifact storage, a scientific worker and ZeroGPU dispatch for supported MRI processing. Gmail supports report notification. [Amoeba](docs/amoeba.md) handles navigation and general research explanations, with a separate local path for saved-report questions; general AI chat uses Groq and does not perform scientific inference. The figures document source architecture rather than asserting the exact live deployment revision.

| Path | Purpose |
| --- | --- |
| `src/` | Application, report views and frozen candidate metadata |
| `api/`, `server/` | Vercel gateway and service adapters |
| `backend/` | FastAPI, local persistence, scientific pipeline and tests |
| `deployment/huggingface-overrides/` | Space-specific source overlay and guarded release manifest |
| [Architecture figures](docs/diagrams/EXPORTS.md) | Editable source and SVG, PDF and PNG exports |

### Local development

Use Node.js 20 or newer and Python 3.11. Install frontend and backend dependencies from the checked-in manifests:

```sh
npm ci
cp .env.example .env
python -m pip install -r backend/requirements.txt
```

Configure secrets privately. In one shell, run `uvicorn main:app --host 127.0.0.1 --port 8002` from `backend/`. From the repository root run `npm run dev -- --host 127.0.0.1 --port 5173` in another shell. Check the frontend with `npm test` and `npm run build`.

Full scientific execution also needs the separate environment in [backend/amfn/requirements.txt](backend/amfn/requirements.txt), the pinned DeepMRIPrep resources, and the authorized model artifact and contract. The restricted data, fitted binaries, signing material and private reports do not belong in Git. See [deployment notes](DEPLOYMENT.md) and the [private Space overlay runbook](deployment/huggingface-overrides/README.md) for provisioning and rollback. Verify the active provider revision and rollback target before using historical commands or release IDs.

## References

- Alexander et al., [Healthy Brain Network research resource](https://doi.org/10.1038/sdata.2017.181), 2017.
- Pion-Tonachini, Kreutz-Delgado and Makeig, [ICLabel](https://pubmed.ncbi.nlm.nih.gov/31103785/), 2019.
- [DeepMRIPrep: structural MRI preprocessing](https://www.nature.com/articles/s43588-026-00953-7).
