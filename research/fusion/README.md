# Repeated ensemble fitting and calibration

[Read the original research source](repeated_ensemble_calibration.py.txt). This is a byte-for-byte snapshot of the archived final fusion stage, not a training command or a production dependency. The text extension prevents accidental import while retaining the original code and checksum.

- Provenance: `ULTIMATE_FUSION_SOURCE.py` in the restricted final fusion archive; byte-identical to zero-indexed cell 34 of the updated combined research notebook.
- Source SHA-256: `2c7641030ee3d4f6874747e2779e6a9c89b008832bd98993c30a23e793b2c911`. This identifies the source, not the deployed fitted artifact.
- The source implements repeated base-model fitting, out-of-fold score pooling, fusion heads, calibration, threshold selection, evaluation and serialization. It includes experimental recipe enumeration as provenance; the deployed configuration is only AMFN Model 3. It was reviewed statically and parsed, not executed or used to refit models.
- The source expects the exact original base-training definitions and authorized study inputs. In the historical environment it recovered those definitions from a prior notebook cell or dynamically executed the source prefix of a local parent archive. Do not execute this snapshot against arbitrary notebook state or archives. Verify the identity and source of the approved parent input first. The separate source adaptation below uses only the checked-in, hash-pinned base definitions and explicit private paths.
- The snapshot contains no participant IDs, measurements, report outputs, credentials, or fitted models. Generic Kaggle paths and internal constants are retained to preserve exact provenance. The original restricted parent file is not redistributed verbatim. Raw inputs, rosters, fold assignments, result tables and artifacts remain private.

See the [research inventory](../README.md) for the rest of the pipeline and sharing limits.

## Share-safe execution adaptation

[`run_final_fusion.py`](run_final_fusion.py) derives from the exact original above. Its SHA-256 is `5db0520bb3cfd5999d5f2bfd7729421071280db94a3b99c1911afb5e59529636`. The original archive SHA-256 is `0961f45dc9e719a5f8911b7b55e657dd75c8e1810087e422f8e14e040344e291`.

The adaptation replaces notebook/archive discovery with the reviewed local copy in [base training](../base/README.md), verifies that source before executing the definitions prefix, uses private configured output/resume paths, and snapshots the adapted source instead of notebook state. The rest retains the original model fitting, calibration, cutoff policies, evaluation and output schema. The archived experimental grid is retained for faithful evaluation; only AMFN Model 3 is deployed.

Using the same private configuration described in [base training](../base/README.md), from the repository root:

```sh
python research/fusion/run_final_fusion.py --config /path/to/private/config.json --check-config
python research/fusion/run_final_fusion.py --config /path/to/private/config.json
```

The first command checks only the path contract. The second is a full research run and requires the exact approved inputs, fold manifests, caches and a suitable isolated environment. Do not run in production or without approval for the required resources. Original research checkpoints may contain participant records and fitted models; never download or resume an untrusted checkpoint. For a clean run set `resume_directory` to null.

Static checks verified exact archived provenance, function/class identity and unchanged numerical experiment sections. Synthetic checks exercised modality pooling, clipping and the constrained shrinkage weights. This is not a full rerun and does not validate numerical parity on the original cohort.
