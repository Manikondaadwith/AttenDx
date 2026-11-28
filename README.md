# AttenDx

AttenDx is a research-use multimodal ADHD-pattern assessment application combining the approved cognitive workflow with EEG, MRI and the frozen AMFN Model 3 pipeline. It does not provide a clinical diagnosis.

## Local development

Use Node.js 20 or newer and Python 3.11 for the scientific environment. Run `npm ci`, copy `.env.example` to a private `.env`, install `backend/requirements.txt` into a Python 3.11 environment, then start the backend with `uvicorn main:app --host 127.0.0.1 --port 8002` from `backend/`. In another terminal run `npm run dev -- --host 127.0.0.1 --port 5173`.

The backend requires private SMTP and authentication secrets. Put them in a local environment file or deployment secret store. Never commit those values. The scientific worker uses `ATTENDX_SCIENTIFIC_PYTHON` for its dedicated Python 3.11 environment. Configure `ATTENDX_MRI_DEVICE=auto`, `cpu` or `cuda`, and keep one scientific worker per host until memory is profiled.

See [DEPLOYMENT.md](DEPLOYMENT.md) for the complete deployment contract.
