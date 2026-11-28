# AttenDx deployment status

Production is at [atten-dx.vercel.app](https://atten-dx.vercel.app/). The browser workflow uses experimental proxies for the model’s HBN and NIH behavioral inputs. The original source path remains available separately through its existing deployment routes.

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
