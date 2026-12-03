# AttenDx release verification

## December 3, 2026: final verification pass

The verified frontend baseline was [GitHub `main` at `7af73b7`](https://github.com/Manikondaadwith/AttenDx/commit/7af73b79debb8dee641c3dc4a8b9bbe4a40002dd) served by [Vercel `dpl_3Efn2F3Qiu2QB2eMTS7zFmSVBL1w`](https://vercel.com/manikondaadwith6-gmailcoms-projects/atten-dx/3Efn2F3Qiu2QB2eMTS7zFmSVBL1w). This is the prior verified frontend rollback reference. To identify the current deployment after publishing this record, resolve the [production alias](https://atten-dx.vercel.app/) in Vercel and compare its Git commit to the intended release on `main`. An HTTP 200 or Ready badge alone does not establish source parity or authenticated report access.

The private Space patch is `f179fe1e58aa9cf9f28fc5fd0fb0a7f4ba2f4c92`, a child of the verified rollback parent `2ad28b445e770d6d69d72b765c87d2973859b60b`. The commit contains only `amoeba_context.py` and `main.py`. Both deployed source hashes match the guarded manifest. Before-and-after checks matched the existing scientific contract SHA-256 and the model SHA-256 displayed in the Space's Xet metadata. The binary was not downloaded or loaded for this release. No model, pipeline, credential, or stored participant record was written.

## Authenticated evidence

- Sign-in, dashboard, Analysis History, account settings, and a refresh of the signed-in session were exercised in production. Both saved development-cohort reports opened and showed distinct EEG, MRI, and cognitive content. Both multimodal PDFs downloaded. The displayed classification score, original NIH Flanker score, and original NIH Card Sort score matched each report's PDF.
- Opening the saved reports and downloading their existing multimodal results did not trigger a new assessment. The saved cognition PDF route may populate an absent PDF cache on older assessments. Do not use it as a read-only integrity check unless the cache already exists, or a disposable test assessment is authorized.
- A direct NIH question on a saved report was answered locally. Minimizing and reopening Amoeba, and reloading the app, preserved the conversation after it loaded. A shorthand Flanker question reproduced a fallback to the combined result on the previous backend. The patch checks task intent before classification fallback, distinguishes original and browser-derived inputs, and uses existing owner-scoped data for report explanations.
- Synthetic checks exercised queued and running precedence and other workflow states without launching new production jobs. Separate client regression checks covered stream recovery. These are not evidence of a new live scientific run or full mobile walkthrough.

- After the updated Space returned to Running, production health displayed the AttenDx name, and the gateway and Turso both passed. In the live NoDX report, the shorthand NIH answers matched the original task values without showing the combined score; modality scores and EEG band powers stayed local. The ADHD report returned its own Flanker score after navigating from NoDX, and its MRI volume answer stayed local.

## Email verification limits

The owner confirmed the OAuth audience was set to In production. Historical owner inbox evidence includes earlier report deliveries and registration OTP receipt. It does not establish when the active Gmail refresh token was issued or that it survived the previous Testing expiry window. The cloud code runs email processing independently of scientific readiness. A controlled release test must verify actual owner-inbox receipt and record delivery mode without reproducing private measurements. No new test email was sent during the authenticated report walkthrough.

## Official documentation

See the [research README](../README.md), [Amoeba documentation](amoeba.md), and [official figure exports](diagrams/EXPORTS.md). The fixtures and demo reports are not independent validation. See the [guarded Space runbook](../deployment/huggingface-overrides/README.md) for verification and rollback.
