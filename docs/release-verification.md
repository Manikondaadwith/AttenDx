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

## Final Research Brief and repository release

The pre-release rollback pair is GitHub [`c2c8695`](https://github.com/Manikondaadwith/AttenDx/commit/c2c86955d025cab25c2a751bad79e466580e0bfa) / Vercel `dpl_63Jh4ukjWy6CZfGx2r94eYdqnAjL` and private Space `f179fe1e58aa9cf9f28fc5fd0fb0a7f4ba2f4c92`. Preserve the earlier checkpoints above. Look up the live production alias to identify the exact serving commit; a successful GitHub write alone does not establish deployment parity.

- The Research Brief and README use the exact title **Multimodal Neuroimaging and Behavioral Feature Fusion for ADHD Classification** and distinguish AttenDx, AMFN Model 3 and Amoeba.
- The two official landscape figures are the [model architecture](diagrams/model-architecture.svg) and [system architecture](diagrams/system-architecture.svg). Editable source and vector PDF/high-resolution PNG exports are in the [figure catalog](diagrams/EXPORTS.md). Research workflow is supplementary.
- The [research source index](../research/README.md) documents the observed original training lineage and includes the byte-identical final fusion source. It does not distribute restricted originals containing participant IDs or imply an independent reproduction run.
- A Vite build and 16 focused frontend/gateway tests passed. A Chromium walkthrough at 320, 390, 768 and 1363 CSS pixels covered public and signed-in layouts using read-only synthetic API responses. History, report sections and chat composer rendered without horizontal page overflow. Production report evidence above remains distinct from this fixture.
- No participant report was created, changed, regenerated or deleted. Do not trigger the live consent workflow with simulated participant answers. Fresh owner-inbox delivery, active grant issuance, seven-day durability and the cached standalone PDF remain verification items unless separately proved.

## Closure: original research source and remaining evidence

The closure changes outside this record are confined to the project README and the research source tree. The approved application frontend, diagrams and frozen scientific runtime are unchanged. The pre-closure GitHub/Vercel rollback pair is `e00ea3058e03889260339d224ee25421374cc2e8` / `dpl_5Q1gtqSwVDkDLS2UKerDtishKYQW`. Resolve the production alias to identify the Vercel deployment for the closure commit.

- The private Space was observed Running on Zero at `f179fe1e58aa9cf9f28fc5fd0fb0a7f4ba2f4c92`. The guarded one-file presentation patch is not applied because the browser platform requires explicit upload approval. Its reviewed file SHA-256 is `e4904ec21cb3af6f8ca83328f976947222800c89ba62503b2810a94f35bebc25`. Only the exact `amoeba_context.py` from review commit `8fd7a327e4ae0b481be6fb46c39fe053bce7d604` is intended for the private Space; do not merge that review branch over main. Keep main's current guarded overlay aligned to the deployed backend until the patch is actually applied and verified.
- The frozen model's SHA-256 was rechecked from the private Space file metadata. No model binary was downloaded or written. The contract was observed at the same active Space revision where its exact digest was previously verified; no scientific bytes are in the closure diff.
- The exact pending cloud source passed seven synthetic saved-report tests covering original NIH answers, browser-proxy separation and ownership, and removal of the repeated provider text. Those are tests of the staged patch, not of deployed Hugging Face behavior. Prior signed-in checks established correct local Flanker/Card Sort responses on existing reports.
- A read-only live Analysis History check showed one existing row marked Email sent, but it did not prove a standalone cognitive cache or match a new inbox receipt. Historical report and OTP receipts exist. No fresh report mail was found in the scoped owner inbox search. Active refresh grant validity, issuance under the production configuration, and durability remain unverified.
- Twenty-one isolated backend tests with temporary storage and mocked provider endpoints passed: PDF download/attachment byte parity, secure-link delivery and consent/owner controls, bounded retries, OTP, and the cloud email worker's independence from science readiness. No real send, assessment, existing report regeneration, or live PDF cache write was triggered.
- See the [research source index](../research/README.md) for provenance, per-component source adaptation hashes, private manifest requirements, and reproduction limits. No collection files, participant rows, models, credentials or expensive reruns were added.

When approval is available, recheck the Space parent and candidate bytes, publish just the approved file, verify the actual resulting revision and gateway before integrating only the corresponding overlay and manifest. Then verify on an existing owner-scoped report that the matching original NIH result is still returned and the repeated provider disclosure is absent. Do not infer success from a staged file or the frontend build alone.
