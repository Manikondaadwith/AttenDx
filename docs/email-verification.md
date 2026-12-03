# AttenDx account and report email

## Local SMTP development

The Vite server at `127.0.0.1:5173` proxies account requests to FastAPI at `127.0.0.1:8002`. Start the backend from `backend/` using `.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8002`. An explicitly empty shell variable overrides the corresponding value in `backend/.env`. Remove temporary review overrides such as an empty `SMTP_HOST` when testing email.

Use the existing server-side `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, and `SMTP_FROM_EMAIL` configuration. Transport encryption defaults on. `AUTH_TOKEN_SECRET` signs sessions and `AUTH_EMAIL_OTP_SECRET` can separately protect verification challenges. Store these settings in private environment files or server environment variables. No AI provider key is required for authentication.

Signup and password recovery use separate email challenges. Codes last ten minutes, allow five incorrect attempts per challenge, and are replaced on resend. The backend supplies a 60-second resend restriction and a `Retry-After` header when applicable. A successfully verified code issues a single-use 15-minute token for its original action. Signup acknowledges eligible requests before attempting delivery. For existing accounts, signup and resend return a conflict before creating a challenge or sending email. Both outcomes count toward the signup request rate limit. A failed transport send is logged without recipient or code, invalidates that challenge, and permits retry. The registration form offers sign-in with the registered email prefilled. Only the unverified challenge, email and deadlines are kept in tab storage so the resend countdown survives refresh. Verification codes, passwords and verified tokens are never persisted there. New passwords require 8–128 characters, at least one ASCII uppercase letter and a digit. Existing password hashes and passwords remain supported.

Sessions are signed bearer tokens with a fixed seven-day lifetime. Restoring a session does not extend its lifetime. Sign-out revokes the presented token on the server when the server is reachable. Password reset invalidates all previous sessions for that account. Authentication migrations add version and challenge state while keeping existing account records. Use a disposable database and an authorized inbox for SMTP acceptance tests.

## Production report delivery

The private backend uses the configured server-side Gmail API sender. Gmail OAuth authorizes that sender, not end-user sign-in. Do not paste, commit or log OAuth client secrets or refresh tokens. A valid current send does not establish the refresh token’s original issuance mode or its long-term durability.

The separate mail worker can process eligible cognitive notifications independently of scientific processing. Multimodal report mail requires a completed owner-scoped report and still-valid delivery preference. Notifications go to the verified address. Minors and other participants receive secure sign-in links when delivery is enabled; eligible adult self-assessments can receive attachments only where enabled. The browser account preference applies to new assessments; multimodal intake also allows a per-assessment setting.

Check the recorded delivery state and confirm actual receipt in the authorized inbox for a controlled test. A queued job or provider acceptance alone does not prove receipt. Use a disposable standalone assessment, not a private HBN report, and do not repeatedly resend. See [release verification](release-verification.md) for dated evidence.
