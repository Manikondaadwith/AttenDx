# Repeated ensemble fitting and calibration

[Read the original research source](repeated_ensemble_calibration.py.txt). This is a byte-for-byte snapshot of the archived final fusion stage, not a training command or a production dependency. The text extension prevents accidental import while retaining the original code and checksum.

- Provenance: `ULTIMATE_FUSION_SOURCE.py` in the restricted final fusion archive; byte-identical to zero-indexed cell 34 of the updated combined research notebook.
- Source SHA-256: `2c7641030ee3d4f6874747e2779e6a9c89b008832bd98993c30a23e793b2c911`. This identifies the source, not the deployed fitted artifact.
- The source implements repeated base-model fitting, out-of-fold score pooling, fusion heads, calibration, threshold selection, evaluation and serialization. It includes experimental recipe enumeration as provenance; the deployed configuration is only AMFN Model 3. It was reviewed statically and parsed, not executed or used to refit models.
- The source expects the exact original base-training definitions and authorized study inputs. In the historical environment it recovered those definitions from a prior notebook cell or dynamically executed the source prefix of a local parent archive. Do not execute this snapshot against arbitrary notebook state or archives. Verify the identity and source of the approved parent input first. Modernizing that recovery/bootstrap behavior requires a separately reviewed reproducibility project.
- The snapshot contains no participant IDs, measurements, report outputs, credentials, or fitted models. Generic Kaggle paths and internal constants are retained to preserve exact provenance. The parent training source, raw inputs, rosters, fold assignments, result tables and artifacts are not included.

See the [research inventory](../README.md) for the rest of the pipeline and sharing limits.
