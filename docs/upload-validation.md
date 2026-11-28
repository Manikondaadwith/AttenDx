# Upload checks and readiness

The guided workflow accepts EDF, EEGLAB SET, or MATLAB MAT files for EEG and single-file NIfTI-1 images (`.nii` or `.nii.gz`) for structural MRI. Uploads are limited to 200 MB. EDF checks extract channel labels/count, sampling rates, and recording duration; SET/MAT checks recognize supported MATLAB container headers only and do not decode the signal. NIfTI checks inspect 3D dimensions, datatype/bit depth, voxel spacing, orientation metadata, and image data length.

These checks do not measure EEG signal quality, MRI image quality, protocol suitability, or preprocessing compatibility. No validated ADHD preprocessing or scientific QC pipeline is included in this checkout. The exploratory report summarizes available file metadata and behavioral measurements only; it does not classify or diagnose ADHD, or label an MRI normal/abnormal. No scientific thresholds are invented by the structural checks.

The EDF parser verifies metadata and record lengths; the report may show an unfiltered preview of the first channel's raw samples for up to 10 seconds. It does not compute signal-quality metrics. SET/MAT files receive header checks only. The NIfTI parser verifies structural integrity and metadata; it does not perform MRI preprocessing or image-quality review. Unsupported encodings are rejected with an explanation and can be retried with a supported file.
