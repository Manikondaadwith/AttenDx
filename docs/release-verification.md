# AttenDx release verification

## 3 December 2026 baseline

- GitHub `main`: `71d8dc5697eacde34a2d2512cf82cfc87fa4eb2d`, containing the Amoeba report-awareness and stream-recovery changes. The previous handoff recorded seven backend and three frontend focused tests passing for that commit. It did not verify live deployment.
- The public Vercel landing page returned HTTP 200 and the public `/api/health` endpoint returned HTTP 200 with status `online`. These responses do not identify the deployed revisions or prove inference readiness; a later gateway probe did not return before its timeout.
- Prior synchronized release IDs reported in the handoff: GitHub `4a518c0280f5a4970972f3d2a1d9d95498570f36`, private Space `3e7575c4c8c25fc0a89f7ca5236818ab9c2e6835`, Vercel `dpl_FnHGPWdfBnQkyeQwTVTry2jWPV84`. Treat these as historical references, not current rollback targets.

## Pre-release blocker (resolved)

Before the approved update, the private Space manifest had old SHA-256 values for the checked-in overrides `amoeba.py` and `amoeba_context.py`. Amoeba was also missing from the upload list. The guarded publisher checks candidate hashes before applying changes. Do not bypass this check or use the historical base revision as the deployment parent. The scientific `amfn/pipeline.py` matched its recorded manifest hash.

## Before release

1. Acquire authorized project access and verify the actual production alias, active Vercel deployment, current private Space SHA, and verified ready-to-restore revisions.
2. Compare live files with the intended Amoeba changes; preserve cloud-only adapters. Build a new minimal patch and manifest from the verified Space parent. Validate hashes without writing to the remote host.
3. Run relevant regression tests and the frontend build. Confirm model contract and available pre/post artifact checksums; do not run expensive new assessments just to check a release.
4. Apply only the affected services, verify the intended revisions explicitly, check health and authorized existing report access without sending mail or changing records, and record rollback instructions.

## Vercel verification after access was connected

Vercel resolved the production alias to READY deployment `dpl_9aw3herDfAvHfTA23tHGeYtAP9rB`, built from GitHub `main` commit `71d8dc5697eacde34a2d2512cf82cfc87fa4eb2d`. An uncached production probe returned HTTP 200 for both health routes. The gateway and Turso reported PASS, and uploads and the report worker were reported enabled. This verifies connectivity, not an authenticated report walkthrough or private Space source parity.

The prior Vercel deployment ID listed above resolves to a READY production deployment for the same project. Its rollback eligibility could not be verified with the current access. The private Space revision and Google Cloud OAuth status remain unverified. No manual deployment or rollback was performed.

## Approved Amoeba backend update

The two-file production Space commit is `2ad28b445e770d6d69d72b765c87d2973859b60b`, with rollback parent `3e7575c4c8c25fc0a89f7ca5236818ab9c2e6835`. The Space restarted and returned to Running. Both deployed source hashes match the guarded manifest; the commit touches neither the Model 3 bundle nor its contract. Gateway and Turso health passed with uploads and the report worker enabled. The owner confirmed the Google OAuth audience is In production; no provider or mail settings changed.

Preflight results: 39 backend regression tests passed, one cloud-only capacity test skipped, and three frontend streaming tests passed. Existing production reports were not rerun or modified. An authenticated report walkthrough and actual email receipt were not part of this check.
