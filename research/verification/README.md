# Frozen-model numerical parity

This is a read-only verification of the archived AMFN Model 3 experiment associated with *Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification*. It does not retrain, read production accounts, change artifacts or thresholds, or publish participant-level data.

## Evidence and limits

| Check | Inputs and comparison | Result |
| --- | --- | --- |
| Historical fusion and decision | 80 archived ensemble base-score rows, replayed using the actual fitted fusion head and calibrator and the checked-in serving code | All 80 decisions matched. Maximum calibrated-score difference: 1.11 × 10⁻¹⁶. Exact equality at the probability cutoff was also tested below, at and above the head-standardized tie cutoff. |
| Development aggregates | 620 archived outer held-out prediction rows, 2 per participant, grouped by participant. ROC-AUC and average precision use mean calibrated scores; decisions use mean signed margins. | All exported metrics checked within 8.33 × 10⁻¹⁷; 310 distinct cases. This recomputes archived decisions and aggregates, not development-fold model fits. |
| Historical aggregates | Archived historical labels and the 80 replayed calibrated scores and decisions | All exported metrics checked within 1.11 × 10⁻¹⁶. Historical evaluation remains retrospective; it is not external validation. |
| Behavioral transformation and scores | 310 authorized archived development feature rows and hit log-reaction-time arrays. Replay the original psychometric/preprocessing functions and each fitted classifier, then compare with serving logic and eight-member means. | 2,480 transformations and scores per classifier. Max transformed-feature difference 2.40 × 10⁻¹², max member score difference 1.61 × 10⁻¹³, max ensemble-mean score difference 5.16 × 10⁻¹⁴. This is numeric parity, not a held-out behavioral performance claim. |
| MRI selector and score | Real archived member states; 3 **synthetic** 113 × 137 × 113 voxel arrays and synthetic metadata, run through original and serving scoring logic | Verified 224,181 stride-two values, 256 selected voxels in each member, and joint/metadata classifier dimensions 262/6. Max per-member blend and eight-member mean differences: 1.11 × 10⁻¹⁶. |

The archived behavioral inputs contain outcome counts and hit log-reaction-time values, not original trial order. For a serving-compatible reconstruction, each condition's hit reaction times are the exponentiated archived values, and non-hit outcomes are filled from their exact counts. The tested features depend on counts and moments, not ordering. Both original NIH Toolbox scores were present; browser estimates were not used.

For MRI, deposited regional/deep cached features and a reference atlas are **not** the original participant voxel arrays. The 224,181-input synthetic check does not prove raw NIfTI, affine or DeepMRIPrep parity on original participant scans. Frozen EEG branch outputs enter the historical replay through the archived base-score table; no new raw EEG preprocessing or Torch model scoring is performed by this checker. End-to-end replay from the raw sources requires the separately authorized MRI maps, original EEG recordings, and matching scientific environment.

Recomputed confusion counts in order **TP / TN / FP / FN** were **171 / 33 / 11 / 95** (development) and **54 / 9 / 2 / 15** (historical). The complete output is [aggregate-results.json](aggregate-results.json), which contains no identifiers, per-person scores, measurements, or dataset rows.

## Repeat locally with authorized files

Use Python 3.12 for the tested verification environment, with the pinned numerical subset of the serving runtime: NumPy 2.2.6, SciPy 1.15.3, pandas 2.2.3, scikit-learn 1.6.1, and joblib 1.5.1. This is a checker environment, not a claim about every historical training dependency. Current SciPy releases do not necessarily deserialize the archived spline format.

Inputs are private archives obtained through authorized access. Do not commit them or the original notebook.

| Authorized input | SHA-256 |
| --- | --- |
| Ultimate fusion archive, including scores, metrics, and frozen ensemble | `0961f45dc9e719a5f8911b7b55e657dd75c8e1810087e422f8e14e040344e291` |
| Original fusion base archive, including development behavior inputs | `94261dab57590e85e5d13592b8b22f0ebf32012807afa808cfde80c61395c745` |
| Original combined research notebook (verified numerical functions in zero-based cell 31) | `570acd60505f725ec6f115c6e3fbe0a5895afde40394afcb7a6dd75a5852b5fa` |
| Frozen model inside the ultimate archive | `bc642ddef9dc37de4f7c4d67103c5e906a4a8e46dc5a08b299a558bd578ce76c` |

```sh
OPENBLAS_NUM_THREADS=1 python research/verification/archived_parity.py \
  --ultimate-archive /private/ultimate-fusion.zip \
  --behavior-archive /private/original-fusion-base.zip \
  --source-notebook /private/original-research.ipynb
```

The verifier uses only the relevant numerical functions from a trusted AttenDx checkout and the checksum-pinned notebook. The final artifact is hash-checked before loading; Torch objects are inert and not numerically evaluated. The ordinary deployment loader is unchanged. The parity tolerance is 2 × 10⁻¹⁰. Serving functions were checked against `backend/amfn/model.py` and `backend/amfn/branches.py` at commit `1c221da0cd8c232be531074c6efc26d36d174231`. Run only with the documented trusted inputs; this is not a generic pickle or notebook runner.
