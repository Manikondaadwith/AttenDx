# Deployment notes

The frontend is a Vite application. Build it with `npm ci && npm run build`, then serve `dist/`. Start FastAPI from `backend/` with Python 3.11 and `uvicorn main:app`. Route `/api` through the authenticated backend.

The existing Hobby Vercel project uses the checked-in `vercel.json` command to enable `VITE_ATTENDX_VERCEL_GATEWAY=1`. The `api/` handlers connect to the private Space using the server-only `ATTENDX_HF_TOKEN` and `ATTENDX_GATEWAY_SECRET`. Keep the gateway flag unset in local development so requests go through the Vite API proxy. Copy only `src/`, `public/`, `api/`, `server/`, `index.html`, `package*.json`, `vite.config.js`, `vercel.json` and `.vercelignore` into Vercel staging. Keep its existing project link and production secrets in Vercel.

The private Space runs the cloud upload, Turso, Gmail and ZeroGPU integrations. Retrieve the current Space revision with an authorized Hugging Face credential before making backend changes. The local SQLite backend and the private Space have different infrastructure adapters. Keep the Space private and pin the scientific artifacts separately from application source.

Set `ATTENDX_HF_WORKER_TOKEN` as a private Space secret with read access to that Space for Gradio dispatch. Use the private worker dispatch diagnostic to check the credential without consuming GPU quota. For approved emailed attachments, set `ATTENDX_ALLOW_GMAIL_REPORT_ATTACHMENTS=true` and select the PDF delivery preference for the assessment. Existing secure-link preferences remain link-only.

Required private settings include `AUTH_TOKEN_SECRET`, `AUTH_EMAIL_OTP_SECRET`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `ATTENDX_AUTH_DB_PATH` and `ATTENDX_UPLOAD_DIR`. Optional settings include `ATTENDX_PUBLIC_APP_URL`, `ATTENDX_SCIENTIFIC_PYTHON`, `ATTENDX_MRI_DEVICE`, `ATTENDX_SCIENCE_THREADS`, `ATTENDX_SCIENCE_TIMEOUT_SECONDS`, `ATTENDX_SCIENCE_START_FREE_MIB` and `ATTENDX_SCIENCE_STOP_FREE_MIB`.

Do not use the local database or uploads. Create deployment database and private storage with account isolation, backups and the retention policy.

Install `backend/amfn/requirements.txt` in a dedicated Python 3.11 environment. The scientific environment requires NumPy, SciPy, pandas, scikit-learn, Joblib, MNE, PyPREP, Picard, ICLabel, FOOOF 1.1.1, nibabel, PyTorch and DeepMRIPrep 0.3.0. Provision pinned DeepMRIPrep templates and weights with the internal asset utility. CUDA requires a compatible driver and matching PyTorch build.

The frozen artifact is `FINAL_ENSEMBLE.joblib` with SHA-256 `bc642ddef9dc37de4f7c4d67103c5e906a4a8e46dc5a08b299a558bd578ce76c`. The selected configuration is `SHRINK__EEG_A__MRI_VBM__BEH_E+BEH_F@@BALANCED`. The artifact and research handoff are excluded because storage and redistribution authorization is not established. Install the checksum-verified artifact into private backend storage and keep it out of frontend assets.

Raw EEG V8, DeepMRIPrep MRI execution and end-to-end trimodal inference remain unverified on the local low-memory laptop. The browser behavioral route is experimental and is not equivalent to original HBN/NIH administration without paired validation. Restricted HBN data and normative materials are excluded. Deployment requires an authorized host, private artifact provisioning, secure persistent storage and raw-input scientific verification.
