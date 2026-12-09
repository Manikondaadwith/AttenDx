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
- That release used the [then-current model schematic](diagrams/model-architecture.svg) and [system architecture](diagrams/system-architecture.svg). The model schematic is now retained only as a historical export. See the [figure catalog](diagrams/EXPORTS.md) for the current approved scientific model figure, existing system architecture and supplementary workflow.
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

## Operational follow-up and research parity

The research-only follow-up ports the original EEG batch, audit, PSD recovery and merge, documents the historical runtime, and adds a share-safe numerical verifier. The approved application interface, figures and production backend runtime are unchanged. The immediately preceding rollback pair is `1c221da0cd8c232be531074c6efc26d36d174231` / `dpl_9HTVSCgZM9JbVA2ZbspueLTmjQYr`; resolve the production alias to verify which Git commit is currently active.

- The signed-in private Space remained Running on Zero at `f179fe1e58aa9cf9f28fc5fd0fb0a7f4ba2f4c92`. The one-file overlay candidate remains pending the existing platform upload approval. No configured Hugging Face connector or linked write workflow was found; this executor has no provisioned Hugging Face CLI/API authentication. Do not bypass the UI gate or merge the sibling review branch. The archived review and exact candidate hash in the preceding section are unchanged.
- Live production health and authenticated app navigation were available. The public gateway confirmed Turso and the scientific-worker gate. The documented private diagnostic page and read-only worker endpoint returned 404 in the accessible session; separate live email-worker and OAuth-grant status were not established.
- The running Space's Gmail diagnostic source is designed to send two operational messages on a fresh invocation. That exceeds the one-message limit and the diagnostic page was not reachable, so it was not triggered. Sending via the separately connected Gmail mailbox would not test the application's OAuth grant. Prior historical receipt stands; no fresh mail or actual provider acceptance was generated.
- The owner account showed four existing History rows and no eligible standalone cognitive report in History or Cognitive assessment. Two additional isolated tests used the exact local and cloud routes, forced cache misses then cache hits, checked authorization, attachment filename and valid PDF bytes, and found identical repeat downloads without sending or queuing email. This is route-level synthetic evidence, not live standalone-report delivery.
- The [archived parity report](../research/verification/README.md) records exact historical decisions and aggregate parity, actual archived behavioral feature/score comparisons, and synthetic voxel scoring results. It does not establish raw EEG, raw MRI, or full refit parity. The [historical environment evidence](../research/environment/README.md) records observed package versions, confirmed model serialization dependencies, and verified cache fingerprints without claiming a complete historical lock.

## Structured report and Research Brief release

The release separates the independently deployable Research Brief and favicon from the
coupled report-delivery update. The former uses the owner-approved original PNG at
`public/assets/amfn-model-architecture.png`. The latter requires a guarded private Space
patch before enabling its assessment and email UI changes on Vercel.

PDF preview, download and permitted attachments use the same owner-scoped presentation
bytes. The additive `presentation_pdf_v2` columns are initialized on first eligible use.
Earlier cognitive evidence remains available for byte-exact verification. Historical
signed source PDFs are not regenerated. Email defaults apply to new eligible assessments;
existing opt-outs and protected delivery for third parties and minors are retained.

Baseline rollback references: GitHub `59a71e1613e20423b5ed142fba0368081bf582b6`,
Vercel `dpl_6b9RP3JJeE6KUBBrYW3TUqiYjYUU`, and private Space
`f179fe1e58aa9cf9f28fc5fd0fb0a7f4ba2f4c92`. A commit alone does not prove that
production serves the new behavior.

The private Space applied the 12-file source overlay as
`a5949297515b0d925627186a3b68a3ded80e71d4`, with the rollback revision above as its
only parent. The Space was verified Running on Zero. The deployed renderer
SHA-256 is `e5d41536b956d08d44c6a288ab4f2f28aaa423efc21877b54aab99f0bdec6166`.
Live gateway, Turso, scientific readiness and independent email-worker liveness
passed. A saved owner report regenerated and downloaded in two A4 pages without
changing its classification or recorded measurements. Live inbox receipt for a
legacy secure-link message does not establish receipt under the revised template.

The deployment did not include model binaries, feature or calibration code,
the scientific contract, or participant records.

## Cognitive intake and exact report documents

Rollback baseline: GitHub `c26ac72c6a62ab1aef050a89508d263c0c83a00a`, Vercel
`dpl_3p5H1fBesYxUjTmCeLkmmM94Podv`, private Space
`a5949297515b0d925627186a3b68a3ded80e71d4`. Deploy the reviewed Space overlay
before updating the production gateway and frontend. Verify the running private
revision and production alias independently after deployment.

- The upload card distinguishes local file reading, the actual upload, server
  verification, and acceptance or rejection. It does not guess server percentages.
  Opening History does not select or submit. Previewing or downloading a candidate
  is separate from explicitly confirming that source. Submission fences against
  a changed source and retains existing durable job idempotency.
- The completed-report cognitive document is addressed by report ID. It is resolved
  from the completed job's exact immutable browser attempt or signed original
  source, not from the session's latest assessment. Existing originals are not
  reformatted, and older reports with insufficient evidence show that their
  cognitive PDF is unavailable. File preparation/cache retry is independent of
  scientific classification. It does not enqueue inference or email.
- All report emails have one authenticated **View Report** action. The canonical
  PDF is attached only when explicitly permitted by the stored delivery mode,
  deployment policy, verified recipient, and eligible adult self-assessment.
  Current participant and guardian consent records do not separately authorize
  email attachments for minors or other participants. Those reports retain one
  protected link, and existing opt-outs are unchanged.
- The hosted operator diagnostic is dormant unless armed in private Space settings.
  It sends only a synthetic, clearly labeled PDF to the verified sender/owner
  address; it creates no assessment or patient record. A durable exclusive
  claim made before the Gmail API call prevents repeat attempts after restarts
  or uncertain responses. Remove the temporary arm after checking status; never
  delete its claim to induce a retry. Provider acceptance and a matching inbox
  checksum are distinct from report-job delivery and do not establish the
  active refresh token's issuance date or indefinite durability.

The private Space deployed this source-only overlay at
`909e0bf95d19e21ea0860aa7d02dd49508b06998`, with the rollback revision above
as its only parent. The authenticated Files page showed Running on Zero. All
11 changed remote source hashes match the release manifest. The frozen contract
digest `d29a05fbd9eaa438d186047168d2cdb68684894a18d29791d25d841f57e1832e`
and frozen model metadata digest
`5c7ba82bcc697100ee18bce216d08c86a58e459a5cfc3f8b4f5be428454074e2`
match the previous release. No model binary was downloaded or rewritten.

The targeted browser checks in `tests/browser/` use only localhost, browser
fixtures and synthetic data. They do not attest to a new production assessment.
A successful GitHub write does not establish the serving Vercel revision;
resolve the production alias and compare its Git commit to main.

Local release results: 72 frontend tests passed, the production build passed,
and 81 backend tests passed with one intentionally skipped cloud-capacity check.
Isolated Chromium verified the intake and picker, plus separate document downloads
and retry on desktop and mobile.

On December 5, 2026 at 15:23:20 UTC the verified owner inbox received exactly one
synthetic transport test through the Space's configured Gmail API grant. It had a
single authenticated History action and a 1,743-byte `application/pdf` attachment
with SHA-256
`1e5a8aa026b8fbea4e23f1accb32251a634a4a812e6c9212f4eaa577bb43d153`,
matching the runtime's logged digest. Its text explicitly identified it as a
synthetic test without participant data. The temporary arm was removed; the
durable one-shot claim remains. This confirms current Gmail transport, not
delivery of a new real assessment or future OAuth refresh-token longevity.

## Signed historical source alias hotfix

The previous release compared generated workspace participant aliases after
verifying a signed source. As each workspace analysis receives a new alias, a
repeat import of the same signed historical source for a minor could fail with
a participant mismatch. The application also treated the original draft's
cancelled status as an authorization failure even when consent remained
acknowledged. An isolated regression reproduced the exact error.

The narrow exception applies only to the existing, unchanged issuer-signed
historical document after verifying its same-participant claim, owner, complete
EEG and MRI hashes and sidecars, sex, age, acquisition, and authorization.
The requested assessment must have acknowledged consent and retain the same
self/other relationship. A prior abandoned draft with acknowledged consent is
distinguished from a withdrawn or declined authorization. PDF import and
History reuse share the check. Unsigned browser-task rules are unchanged.

The verified one-file Space hotfix is `47bcafc9e68d49755b9ebd7ab1e58e0d8ddf02bd`,
with rollback parent `909e0bf95d19e21ea0860aa7d02dd49508b06998` and source SHA-256
`dc69fd1d31d1323adf0dc434dbda8c65b834a94f00bfa6c315d527c25f6d4a5b`.
Frontend rollback: GitHub `efe571c22f7bc123d8ed38f8ede43b04e3b348aa` /
Vercel `dpl_5io7BDtvZvZ1DVzGznj8trDVWDGX`. Tests: 82 Python passed, one
existing cloud-only skip; 72 JavaScript passed; production build passed.
No scientific files, recordings, report contents, or consent records are
included in the deployment. Verify the Vercel production alias against main.

## Universal cognitive document and report email release

Rollback: GitHub `799a344bf1f17c94ef64829bc7b06f7df90ac56d`, production Vercel
`dpl_F2R4fPpKwfDc3qXB4t4gqh63qrKi`, and private Space
`47bcafc9e68d49755b9ebd7ab1e58e0d8ddf02bd`. The Space's atomic nine-file
commit is `28b5c07f7c0f561c867f494dea21afe8fc3bddf4`, directly on the checked
rollback parent. Compare the serving alias's commit with GitHub main after
publication. The schema additions are nullable presentation caches and do not
change original evidence or scientific records.

- One user-facing cognitive template renders recorded browser and verified
  imported measurements. Reuse and completed-report downloads resolve the exact
  source, cache an owner-scoped presentation, and never run the scientific model.
  The earlier signed source and browser issued bytes remain intact. When a new
  presentation is imported, only exact issued bytes resolve to the original;
  unchanged participant, consent, recording and original expiry checks apply.
- For an eligible opted-in adult self-assessment and a verified account inbox,
  the standalone worker attaches one canonical cognitive PDF. The multimodal
  worker includes both canonical PDFs in one message. Each notification has one
  authenticated View Report action. A missing required PDF does not produce a
  partial attachment email. Existing opt-outs and the deployment attachment
  setting are enforced. Protected link delivery remains in place where approved
  email attachment authorization is absent. General research participation,
  access to recordings, or permission to operate the account does not establish
  recipient- and channel-specific attachment authorization for a minor.
- Local verification: 89 Python tests passed, one existing optional cloud
  capacity test skipped; 72 JavaScript tests and the Vite production build passed.
  Isolated completion/worker checks serialized real MIME and compared its PDFs
  byte-for-byte to authenticated routes, with final transport intercepted.
  No fresh participant or live attachment email was generated in testing.
- Clinical classifications, scores, preprocessing, and artifacts remain frozen.
  EEG feature coverage is not the eyes-closed quality gate. That gate requires
  three usable intervals and at least 42 seconds of clean data. The frozen
  transform imputes missing spectral features and passes missingness indicators
  to the EEG model. A partial vector alone is not an acceptance failure.

## Authorized report delivery and persisted job notifications

This source revision separates scientific completion, canonical document preparation and Gmail delivery. The release keeps the prior scientific/model files and thresholds unchanged. An account setting defaults on, honors legacy browser opt-outs when the browser reconnects, and is checked again before a queued assessment notification is sent. Intake binds attachment requests to the verified account and the document source; external authorization remains required when authority or dataset delivery rights cannot be established in routine intake.

Deployment order: verify the private Space parent and guarded source manifest; apply the additive Turso schema before starting either worker; verify the gateway and both workers; then promote the paired frontend. Roll back the frontend to the previous production deployment and restore the previous Space source if activation fails. The additive delivery tables need not be dropped on rollback. Do not resend historical reports.

The optional one-shot release probe is explicitly armed only for the designated verified sender inbox. It uses the production worker code and Gmail transport with labeled synthetic documents in isolated disposable SQLite, and an exclusive persistent marker per report kind. Inbox proof requires attached filenames, MIME types and hashes, not just provider acceptance. No probe row is stored in production Turso, so probe success is not proof of live report ownership or production Turso persistence. Those checks require separate evidence. Do not delete the markers to retry an ambiguous send.

Suggested diagram wording (diagram unchanged): **Independent Email Worker: queues authorized PDF or secure-link delivery, and sends completion, delay and failure notices with safe retries.** Label the return arrow **Optional email notifications**.

Candidate verification: 116 Python tests passed, one optional case skipped, and 17 subtests passed. Thirteen focused hosted-layout tests passed. Node passed 79 tests, the production build passed, and an isolated mobile Chromium run verified status transitions, sign-in return, and account preference migration. The production inbox and deployment checks must be recorded separately once observed.
