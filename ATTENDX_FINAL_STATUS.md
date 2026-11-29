# AttenDx deployment status

Production is at [atten-dx.vercel.app](https://atten-dx.vercel.app/). The browser workflow uses experimental proxies for the model’s HBN and NIH behavioral inputs. The original source path remains available separately through its existing deployment routes.

## 29 November 2026 refinement checkpoint

The assessment list now uses four account-scoped SQL statements for any nonempty workspace, replacing a list query followed by four or more queries per session. Onboarding and collection reads overlap. Workspace links prefetch their route on hover or keyboard focus, and History reuses report metadata for up to 20 seconds while retaining explicit and job-triggered refreshes.

| Authenticated production read | Before median | After median |
| --- | ---: | ---: |
| Assessment list | 8.618 s | 4.112 s |
| Onboarding | 3.107 s | 3.387 s |
| Reports | 3.243 s | 3.165 s |

Three sequential samples per endpoint used the same existing owner session. The assessment list returned HTTP 200 and 97,353 bytes in all six successful before/after measurements. This is a 52% lower median for that endpoint. The first patched Space build temporarily returned 502 for the assessment list because the guarded Turso adapter accepts statements starting with SELECT. The corrected subqueries preserve the guard and passed three production reads. One browser check on the corrected release rendered the first History view in 998 ms and subsequent visits in 25 and 24 ms. Full startup and provider cold-start latency were not measured separately.

The saved live report remained accessible and served a 72,794-byte PDF. Its persisted timing breakdown included 5.068 s validation, 38.177 s EEG preprocessing, 14.281 s MRI preprocessing, 0.059 s behavioral processing and 0.080 s fusion. These are prior computation timings read from the report. This pass did not repeat scientific processing. The worker already caches loaded model state within each bounded scientific subprocess, and the Space provisions pinned MRI assets at startup. Upload throughput, cold GPU availability, storage transfer, PDF rendering and Gmail time were not measured independently.

The Focus timing change limits automatic interruption to active timed tasks. Instructions and checkpoint-save screens can regain focus without a restart dialog. Hidden or unfocused timed trials are discarded back to the last completed-task checkpoint. The 37 frontend tests and Vite build passed. The existing local backend regression exercises standalone completion, owner isolation, PDF generation and History listing. The development-only report preview remains available via `/?report-preview=model3`. Browser PDF import and History reuse for experimental proxy measurements still require a trustworthy participant/assessment linkage and a shared approved route; the production gateway still blocks browser PDF import. Three-route feature equivalence remains unverified.

Amoeba now resolves the current session, job and report with server-side owner checks. It can describe saved cognitive task availability and the actual scientific processing stage using allowlisted status fields. Its instructions reflect the deployed workflow and research scope. A local regression tested owner access, foreign session/job/report rejection and the absence of IDs, measurements and internal failure details in the Groq prompt. Cross-report comparisons and opt-in explanations of private findings still need an implementation. Groq was mocked for the regression and browser reconnection blocked a fresh live turn on the final revision.

Local verification passed 32 backend tests, 37 frontend tests and the production build. The final read-only production smoke returned HTTP 200 for the website and health, and gateway/Turso PASS. The authenticated saved report and PDF were verified on the preceding performance release, before the Focus and Amoeba changes. No email was sent again, and raw scientific processing was not repeated. A browser retest of live Focus interruption and the final Groq context remains pending.

GitHub is private on `main`. Performance changes are `d4258f1` and `776c740`, Focus and its checkpoint are `de005ed`, and Amoeba is `a4ce79a`. The private Space is running `4b1fafc77a311924c21f508a7f35de3b4c1aef0e`. The verified production alias resolved to the ready Git-connected Vercel build `dpl_3pF8jTiwBT96Xsy1eHqHRvVxGJh4`; the staging upload was `dpl_URDKVd6nygMLWZszB6CEoHoXDToQ`. The changed frontend and gateway files match the local Vercel staging copy. Vercel is Hobby and the Space is private on its existing ZeroGPU hardware. No tier, billing or quota configuration changed. Other providers' account-level billing switches were not independently verified in this pass. No Azure project binding was found.

To roll back the complete refinement pass, promote Vercel deployment `dpl_411NQjDux7ipaamNRk2cLdYar5Ab` and restore only the affected Python source files from private Space revision `8503aebcf7d5cc9b11df65b78f51756fac5dfb52` in a new commit. Preserve mounted data and secrets. The source revisions above provide recoverable checkpoints. The final freeze tag, report layout and UI polish remain pending.

## Gmail OAuth durability

Google issues seven-day refresh tokens for External OAuth apps in Testing that request Gmail access. Moving the correct project to an eligible production configuration removes that fixed Testing limit for newly issued grants. Refresh tokens can still expire or be revoked. Gmail `gmail.send` is a sensitive, send-only scope. Google's production verification requirements and limited personal-use exception depend on who authorizes the app. AttenDx currently uses one server-side Gmail sender. [Google token expiration policy](https://developers.google.com/identity/protocols/oauth2#expiration) · [Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Sensitive scope verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification)

The last verified delivery was the live report attachment documented below. In the existing authenticated Brave session, Google Auth Platform for project `attendx-516114` showed the AttenDx brand and **Audience: External / Publishing status: Testing**. The remaining console navigation did not finish. No OAuth grant or Space Gmail secret was changed. The currently configured credential retains its Testing lifetime.

To complete migration, open the correct Google Auth Platform project in Brave Beta and approve the Playwright connection for its tab. Verify Audience, Branding, Clients, Data Access and Verification Center. If Google requires verification, supply the real operator details, an approved public privacy policy and domain ownership evidence. After publishing, authorize the same Gmail sender with the send-only scope and offline access. Validate the new refresh token with the existing OAuth client before updating `GMAIL_REFRESH_TOKEN` in the private Space. Keep the old grant active through the cutover and verify one authorized live delivery before retiring it.

## 29 November 2026 production assessment verified

- The owner confirmed authorization for the saved recordings. Changed the saved assessment’s delivery preference to PDF attachment under that authorization and retried through the authenticated production gateway. The API returned 202 and reused the existing job ID. The job progressed through EEG preprocessing, MRI preprocessing and report generation, then completed. Existing recordings and completed cognitive tasks were reused.
- The persisted result uses eight members of the frozen Model 3 and has 37 EEG features. Production labels this assessment an experimental browser-proxy result. Authenticated Analysis History returned one copy of the report.
- Opened the report page in the existing Brave Beta session. Verified the EEG, MRI and cognitive sections and the experimental label. The authenticated visualization endpoints returned 129 EEG sensor locations, a real MRI slice, the aligned 113 × 137 × 113 grid and available tissue data.
- Verified the authenticated PDF response and clicked **Download PDF** in Brave. The saved file is a two-page, 72,794-byte PDF 1.4 document. It was moved out of the source tree into private local storage.
- The production job reported email status `sent`. The authorized Gmail inbox contained one matching report message with the same report link and a 72,794-byte `application/pdf` attachment named `AttenDx-report.pdf`.
- The verified workflow used the existing Vercel deployment `dpl_411NQjDux7ipaamNRk2cLdYar5Ab` and private Space source revision `8503aebcf7d5cc9b11df65b78f51756fac5dfb52`. This pass required no application changes or redeployment. No paid resources or infrastructure changes were made.

The entries below preserve the earlier diagnostic and deployment history. The production verification above supersedes the earlier pending items for this assessment.

## 29 November 2026 worker credential repaired

- Connected Playwright MCP in extension mode to the running Brave Beta profile. The existing authenticated Hugging Face and AttenDx tabs were accessible. Created a dedicated fine-grained token with read access to the single private Space and installed it as `ATTENDX_HF_WORKER_TOKEN`. Confirmed secret activation with the private worker diagnostic. Identity and Gradio configuration returned 200, a deliberately malformed MRI request reached schema validation and returned 422, and the CPU queue POST and SSE stream both returned 200 and completed. No unrelated secrets changed.
- Set and read back `ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS=true`. The authenticated production assessment response confirms attachment opt-in is available. Authenticated collection and history returned 200 in 6,579 ms and 3,325 ms on one observed request each. These are individual observations.
- The actual scientific worker passed a private synthetic report probe with raw generated EEG, a checksum-pinned public MRI, and synthetic behavior. Elapsed time was 40.089 s. All 37 EEG features were finite, with 70 clean eyes-closed seconds in five intervals. The worker used the eight-member frozen ensemble, produced EEG and native/gray MRI visual artifacts plus tissue maps, and rendered a structurally valid 66,040-byte PDF. Optional tissue composition and group attribution were unavailable for this fixture.
- The saved failed assessment still has both HBN recording inputs and completed cognition. Its email preference is link-only. The available project records do not establish permission to process those HBN recordings on Hugging Face. The assessment was left unchanged. The synthetic probe does not write an owner history entry or send mail. Live production report persistence, authenticated PDF download, and Gmail attachment receipt still need an authorized assessment and a separate PDF opt-in.
- Vercel remains at `dpl_411NQjDux7ipaamNRk2cLdYar5Ab`, and the private Space source remains at `8503aebcf7d5cc9b11df65b78f51756fac5dfb52`. This pass required only Space environment changes and this documentation update. No paid resources or hardware changes were used.

To complete the saved workflow, confirm that the applicable HBN authorization covers cloud processing of the saved EEG and MRI on the private Space. Select PDF attachment explicitly if the applicable authorization also covers emailing the report. Alternatively, use a new synthetic/public assessment in the deployed owner workflow. Verify that exactly one job and report persist, then check the report views, authenticated PDF download and inbox receipt.

## 29 November 2026 follow-up

- Production serves Vercel deployment `dpl_411NQjDux7ipaamNRk2cLdYar5Ab`. The private Hugging Face Space is running revision `8503aebcf7d5cc9b11df65b78f51756fac5dfb52`. The prior Space revision was `c30ea2897e211c2695a02937504d29296451c9ad`. The source snapshot and runtime logs confirmed that the previous Turso short-transaction patch had deployed. A full job is still needed to test durable claim, heartbeat, persistence and retry with the repaired credential.
- The configured `ATTENDX_HF_WORKER_TOKEN` returned 401 from Hugging Face identity and 404 from private Gradio configuration, MRI submission and CPU submission. The restored CLI credential successfully accessed the same routes and completed a CPU callback. Production now checks MRI worker access before starting EEG computation. The worker still needs a replacement credential with read access scoped to the private Space.
- An authenticated live ZeroGPU test used the checksum-pinned public template. DeepMRIPrep completed in 12.834 seconds of GPU callback work and 15.02 seconds from API submission. It produced the 113 × 137 × 113 aligned map, a finite 224181-voxel vector and all three tissue files. The optional tissue composition summary was unavailable for this fixture. The test used the CLI credential and exercised the MRI computation independently of the report worker.
- The deployed frozen model passed 171 numerical checks over three synthetic feature cases with eight ensemble members. Maximum absolute error was `2.98e-7` at tolerance `1e-6`. Threshold and decision ties matched. This probe did not process raw recordings.
- Local and cloud report delivery now support a distinct PDF preference. Existing link-only preferences are preserved. Attachments require the deployment’s operator opt-in, the user’s PDF opt-in, active consent and a verified recipient. The MIME test confirmed PDF bytes, preference enforcement and one delivery under normal completion. Local tests passed with 32 backend and 37 frontend tests, the build passed, and the read-only Vercel smoke check passed. Live Gmail attachment receipt remains unverified.
- Playwright MCP initialized from the configured extension server. The default connection looked in the Chrome profile. Explicitly selecting the running Brave Beta and its existing Default profile found the installed extension, but the approval window expired before tab access was granted. No additional browser or profile was started.
- Vercel remains on Hobby. The Space remained private on ZeroGPU, and the CLI identified a non-Pro owner. The private storage bucket reported 197,894,772 bytes. No hardware, access policy or billing settings were changed.

### Current actions needed

1. In the Brave Beta Playwright connection tab, click **Allow & select** and select the existing AttenDx, Hugging Face and Gmail tabs. The integration must target the installed Brave Beta executable at `/usr/bin/brave-beta`.
2. Create a fine-grained Hugging Face token with read access to `manikondaadwith/attendx-backend` and place it in the Space’s **Settings → Variables and secrets** as `ATTENDX_HF_WORKER_TOKEN`. Keep the token in that secret store. After the Space restarts, the private **Check report worker dispatch** diagnostic should show identity and CPU route/stream acceptance and MRI schema validation. Retry an authorized fixture on the saved inputs.
3. If attachments are authorized for this deployment’s data, enable `ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS=true` in the Space. Verify PDF opt-in and delivery using a synthetic or public assessment and the verified owner inbox. The original HBN path requires its own authorization.

For this follow-up, roll Vercel back to `dpl_7793SruJmw5fKa8TxZbFF5FRZ3Mh` and revert the Space source to the contents of `c30ea2897e211c2695a02937504d29296451c9ad` in a new Space commit. Keep the database and bucket mounted and preserve existing secrets and recordings.

## Earlier deployment record

## Revisions and changes

- The initial Vercel production deployment was `dpl_3tdAHyqvSpvfWgWXDkHKRoAhsk7p`, with entry bundle `index-C4huxrMW.js`. It matched the build from the local staging snapshot.
- Production now serves Vercel deployment `dpl_7793SruJmw5fKa8TxZbFF5FRZ3Mh` with entry bundle `index-BkhqRp_w.js`. Vercel CLI confirmed it is Ready and the public alias returned the new bundle.
- The private Hugging Face Space’s last locally cached MRI worker revision is `7bf4b7465a4023ba45e6eee5d308325fabd5cbad`. The current remote revision and startup logs require an authenticated Space connection. The Space was left in its existing configuration.
- The frontend source and the reviewed gateway handlers are now in the original AttenDx tree. The Vercel staging directory was updated from that tree. Vercel uses `VITE_ATTENDX_VERCEL_GATEWAY=1` at build time. Local Vite uses the existing backend API paths and preserves local multipart uploads and signed PDF import.
- `src/App.jsx` defers report, task, workspace and assistant code until the relevant view loads. It also throttles overlapping account revalidation. `src/services/participantRepository.js` shares simultaneous private report and job reads within one session. `src/services/useMultimodalJobs.js` pauses polling in hidden tabs and backs off after an error.
- `src/api.js`, `src/pages/Multimodal.jsx`, `src/services/pilotAuthUrl.js`, `src/services/pilotAssessmentUrl.js`, `api/` and `server/` preserve the working Vercel transport, chunked recording intake, automatic browser-task submission and original-source option. `.gitignore`, `.vercelignore` and Vite’s file rules exclude private deployment files and model bundles.

## Scientific failure and live verification limits

The historical MRI worker received an HTTP failure during Gradio dispatch before it could verify the callback outputs. The historical report-worker log also records a failed Turso stream on a heartbeat transaction. The later installer contains short-lived report transactions and separate status diagnostics for Gradio submission and result streaming. The private Space API returned 401 without credentials, the local Hub credential store held no login, the Git credential helper yielded no Space credential, and Vercel returned placeholders for its sensitive values. The Brave integration reported its browser access host unavailable. These facts prevent confirmation of which MRI/queue patch currently runs or what HTTP response the private GPU callback currently returns. No MRI repair or Turso fix is claimed here.

| Check | Evidence |
| --- | --- |
| Local regression | 37 frontend tests and 31 backend tests passed. The suites cover upload bundle selection, workspace and job behavior, authorization, and report/PDF fixtures. |
| Local services | Frontend and API health returned HTTP 200. |
| Live gateway before changes | HTTP 200 for HTML, gateway check and health. Gateway check reported Turso reachable and worker/uploads enabled. |
| Live gateway after changes | HTTP 200 for HTML, both entry assets, gateway check and health. Requests without an AttenDx session returned 401 for auth session, reports, report visuals and Amoeba history. Re-run with `node scripts/smoke-vercel.mjs`. |
| Live authentication, test upload, cognitive completion and automatic submission | Pending an authorized live fixture account or authenticated browser access. |
| Live GPU invocation, MRI map, EEG, behavioral transform and frozen inference | Pending private Space access, free quota verification and an authorized synthetic/public assessment. |
| Live history, report visualizations, PDF download and Gmail inbox attachment | Pending a completed live fixture assessment and inbox access. Earlier fixture tests do not establish live delivery. |
| Live Amoeba and upload throughput | Authenticated measurement pending. |

The scientific source, frozen feature contracts and classification threshold were preserved. Heavy local processing was deferred because only 230 MiB RAM was available during the audit. No real participant data was uploaded or emailed.

## Performance

The two initial gzip assets fell from 178,215 bytes to approximately 112,155 bytes, a 37% reduction. The baseline uses the locally built asset files with the same names served by the original deployment. The second measurement uses the live deployment’s assets.

| Live request | Before median, range | After median, range |
| --- | --- | --- |
| HTML | 0.279 s, 0.196–0.347 s | 0.104 s, 0.075–0.112 s |
| Gateway check with Turso | 1.920 s, 1.751–2.226 s | 1.728 s, 1.708–1.841 s |
| Backend health through Vercel | 0.424 s, 0.354–0.525 s | 0.376 s, 0.336–0.456 s |

Five serial requests per endpoint from this host. These are network observations, with curl before and Python urllib after. Each range includes the sample maximum, which is the nearest-rank p95 for five requests. The gateway check includes both network hops and a shallow database check. Isolated Turso latency, cold starts and authenticated UI navigation still need instrumentation and a live fixture.

## Zero-cost settings

Vercel CLI confirmed the active team is on Hobby. The other providers’ private account tier, free quota remaining and billing switches could not be verified with the accessible credentials. No plan, hardware, quota, billing, persistent-storage or Azure configuration was changed. No Azure CLI or project binding was available. Check the provider limits before running the cloud fixture. [Vercel Hobby](https://vercel.com/docs/plans/hobby) · [ZeroGPU quotas](https://huggingface.co/docs/hub/main/spaces-zerogpu) · [HF private storage](https://huggingface.co/docs/hub/main/en/storage-limits) · [Turso pricing](https://turso.tech/pricing) · [Gmail API quotas](https://developers.google.com/workspace/gmail/api/guides/quotas) · [Groq rate limits](https://console.groq.com/docs/rate-limits)

## Remaining actions

1. Restore an authorized Brave connection or log the deployment environment into the private Space with a token scoped to `manikondaadwith/attendx-backend`. Use the existing Hugging Face CLI login prompt. Verify the current commit, private visibility, worker token scope, runtime logs, and actual free allowances for ZeroGPU, the bucket, Turso, Gmail and Groq before enabling additional test traffic.
2. Compare the current Space source with the cached revision and `fix_attendx_report_runtime.py`. Test the private Gradio API metadata and a single authorized public MRI callback. Record submission status, SSE result status, and callback duration. Verify the 113 × 137 × 113 map, 224181-vector, short-lived Turso heartbeat writes and persisted job status before attempting a full report.
3. Run one authorized synthetic/public fixture from sign-in through PDF and history. Verify the opt-in Gmail attachment in the test inbox, then repeat sign-in and refresh to check durability and duplicate suppression. Check the current Gmail OAuth renewal date. External Testing tokens with Gmail scopes expire after seven days under Google’s documented policy. [Google OAuth token expiration](https://developers.google.com/identity/protocols/oauth2#expiration)

## Rollback

In the existing Hobby Vercel project, promote the previous ready deployment `dpl_3tdAHyqvSpvfWgWXDkHKRoAhsk7p` back to the production alias using the project dashboard. The pre-change staging source is also in `/tmp/attendx-staging-source.9ClHNW` for this host session. For GitHub, revert the new source commit on `main` and redeploy the reverted frontend. The private Space, Turso database and mounted recordings require no rollback for this frontend change.
