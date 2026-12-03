# Multimodal intake and AMFN integration

The workspace uses an account-owned analysis ID. It saves the participant’s age and source sex, a versioned permission attestation, and accepted recording references. The app’s attestation does not replace study consent, data-use authorization or other required approvals. A failed recording check preserves the last accepted recording. Replacing a recording invalidates processing based on the earlier input.

## Input and inference paths

| Input | Original-source workflow |
| --- | --- |
| EEG | Structural upload checks are distinct from scientific preprocessing. The worker processes compatible resting-state recordings into 37 eyes-closed features, then applies each member’s saved transforms. |
| Structural MRI | The worker prepares modulated, smoothed gray matter with DeepMRIPrep. The model requires the frozen reference grid, stride-two sampling, fitted voxel selection and six demographic and acquisition covariates. A NIfTI header alone cannot establish the trained HBN site/protocol categories. |
| Cognition | Original HBN ACE_SAAT trials and NIH Toolbox scores require verified provenance and binding to the account, participant and recordings. Signed original-source import is different from a normal browser-generated cognitive PDF. History reuse is offered only for eligible sources. |
| Model | The worker applies the frozen classifiers, member averaging, cognitive score pooling, shrinkage-weighted late fusion, calibration and decision rule. See the [README](../README.md) for methodology and evaluation. |

In the private deployment, supported linked browser tasks can supply experimental proxy inputs. Such reports are labeled experimental; proxy values are not original HBN/NIH scores. The local original-source worker does not accept the proxies as equivalent. Downloading or selecting a descriptive standalone PDF does not make it a compatible original-source input.

## Jobs and secure delivery

An explicit analysis submission queues an owner-scoped job using the verified input snapshot. Status follows that job across navigation. Opening a completed saved report does not request new inference or another notification. Email delivery state is separate from report availability.

The browser account preference supplies the default for new assessments. Multimodal intake offers no email, a secure sign-in link, or a PDF attachment when eligible. Minors and other participants receive secure sign-in links if delivery is enabled. Attachments are limited to eligible adult self-assessments and require server support. Report notifications are addressed only to the verified account, subject to consent and authorization. See [email delivery](email-verification.md) for verification details.
