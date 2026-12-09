"""SQLite-backed researcher accounts with additive participant-workspace tables."""
import binascii
import hashlib
import logging
import hmac
import base64
import json
import os
import re
import secrets
import sqlite3
import smtplib
import ssl
import time
import uuid
from email.message import EmailMessage
from mail_brand import add_branded_body
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

router = APIRouter(prefix="/api/auth", tags=["authentication"])
log = logging.getLogger("attendx.auth")
CODE_TTL = 600
RESEND_DELAY = 60
VERIFIED_TTL = 900
CODE_ATTEMPTS = 5
SESSION_TTL = 604800
DB_PATH = Path(os.getenv("ATTENDX_AUTH_DB_PATH", Path(__file__).with_name("auth.sqlite3"))).resolve()


class Credentials(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=1024)
    name: str = Field(default="", max_length=120)
    role: str = Field(default="researcher", pattern=r"^(researcher|clinician)$")
    verification_token: str = Field(default="", max_length=200)
    terms_accepted: bool = False


class EmailCodeRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    code: str = Field(pattern=r"^[0-9]{6}$")
    challenge: str = Field(min_length=32, max_length=128)


class EmailOnlyRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)


class PasswordReset(Credentials):
    verification_token: str = Field(min_length=32, max_length=128)


class AssessmentEmailPreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool
    migrate_legacy: StrictBool = False


ACCOUNT_EMAIL_PREFERENCE_SCHEMA = "CREATE TABLE IF NOT EXISTS account_email_preferences (owner_user_id TEXT NOT NULL PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))"


def ensure_email_preference_schema(connection):
    connection.execute(ACCOUNT_EMAIL_PREFERENCE_SCHEMA)


def _account_email_preference(connection, owner):
    return connection.execute("""
        SELECT COALESCE(p.enabled, 1) AS enabled
        FROM users u LEFT JOIN account_email_preferences p ON p.owner_user_id=u.user_id
        WHERE u.user_id=? AND u.email_verified=1
    """, (owner,)).fetchone()


def account_email_enabled(connection, owner):
    """Existing, verified accounts without an explicit preference default to enabled."""
    row = _account_email_preference(connection, owner)
    return row is not None and bool(row["enabled"])


def db():
    # Context-scoped remote connection for the private application diagnostic only.
    from turso_adapter import probe_factory
    factory = probe_factory.get()
    if factory is not None:
        return factory()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not DB_PATH.exists():
        DB_PATH.touch(mode=0o600, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("CREATE TABLE IF NOT EXISTS users (email TEXT PRIMARY KEY, name TEXT NOT NULL, participant_id TEXT NOT NULL, password_hash TEXT NOT NULL, created_at INTEGER NOT NULL)")
    connection.execute("""CREATE TABLE IF NOT EXISTS pending_signups (
        email TEXT PRIMARY KEY, name TEXT NOT NULL, participant_id TEXT NOT NULL,
        password_hash TEXT NOT NULL, user_id TEXT NOT NULL, role TEXT NOT NULL,
        otp_hash TEXT, otp_expires_at INTEGER, otp_sent_at INTEGER,
        otp_attempts INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS signup_email_codes (
        email TEXT PRIMARY KEY, otp_hash TEXT, otp_expires_at INTEGER,
        otp_sent_at INTEGER, otp_attempts INTEGER NOT NULL DEFAULT 0,
        verified_token_hash TEXT, verified_expires_at INTEGER
    )""")
    columns = {row[1] for row in connection.execute("PRAGMA table_info(users)")}
    if "user_id" not in columns:
        connection.execute("ALTER TABLE users ADD COLUMN user_id TEXT")
    if "role" not in columns:
        connection.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'researcher'")
    if "email_verified" not in columns:
        # Existing accounts predate email verification and remain verified.
        connection.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1")
    for column, declaration in (
        ("email_otp_hash", "TEXT"),
        ("email_otp_expires_at", "INTEGER"),
        ("email_otp_sent_at", "INTEGER"),
        ("email_otp_attempts", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if column not in columns:
            connection.execute(f"ALTER TABLE users ADD COLUMN {column} {declaration}")
    for row in connection.execute("SELECT email FROM users WHERE user_id IS NULL OR user_id='' ").fetchall():
        connection.execute("UPDATE users SET user_id=? WHERE email=?", (str(uuid.uuid4()), row["email"]))
    if "auth_version" not in columns:
        connection.execute("ALTER TABLE users ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 0")
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_user_id ON users(user_id)")
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_normalized_email ON users(lower(trim(email)))")
    ensure_email_preference_schema(connection)
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS auth_email_challenges (
            purpose TEXT NOT NULL,
            email TEXT NOT NULL,
            challenge_hash TEXT NOT NULL,
            code_hash TEXT,
            sent_at INTEGER NOT NULL,
            code_expires_at INTEGER NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            verification_hash TEXT,
            verification_expires_at INTEGER,
            PRIMARY KEY(purpose, email)
        );
        CREATE TABLE IF NOT EXISTS auth_rate_limits (
            bucket TEXT PRIMARY KEY,
            attempts INTEGER NOT NULL,
            expires_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_auth_rate_expiry ON auth_rate_limits(expires_at);
        CREATE TABLE IF NOT EXISTS revoked_auth_sessions (
            token_hash TEXT PRIMARY KEY,
            expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            applied_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS participants (
            participant_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            FOREIGN KEY(owner_user_id) REFERENCES users(user_id) ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS idx_participants_owner ON participants(owner_user_id, created_at);
        CREATE TABLE IF NOT EXISTS assessment_sessions (
            session_id TEXT PRIMARY KEY,
            participant_id TEXT NOT NULL,
            owner_user_id TEXT NOT NULL,
            session_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'in_progress',
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            consent_status TEXT NOT NULL DEFAULT 'pending',
            consent_recorded_at TEXT,
            consent_data_json TEXT,
            FOREIGN KEY(participant_id) REFERENCES participants(participant_id) ON DELETE RESTRICT,
            FOREIGN KEY(owner_user_id) REFERENCES users(user_id) ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS idx_assessment_sessions_owner ON assessment_sessions(owner_user_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_assessment_sessions_participant ON assessment_sessions(participant_id, session_date);
        CREATE TABLE IF NOT EXISTS workspace_onboarding (
            owner_user_id TEXT PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
            tour_requested INTEGER NOT NULL CHECK(tour_requested IN (0,1)),
            completed_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS guided_profiles (
            owner_user_id TEXT PRIMARY KEY REFERENCES users(user_id),
            name TEXT NOT NULL,
            age_group TEXT NOT NULL CHECK(age_group IN ('adult','minor')),
            participant_id TEXT NOT NULL REFERENCES participants(participant_id),
            session_id TEXT NOT NULL REFERENCES assessment_sessions(session_id)
        );
        CREATE TABLE IF NOT EXISTS uploaded_assets (
            asset_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            modality TEXT NOT NULL CHECK(modality IN ('eeg','mri')),
            original_filename TEXT NOT NULL,
            stored_filename TEXT NOT NULL,
            storage_path TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL,
            upload_status TEXT NOT NULL,
            validation_status TEXT NOT NULL,
            processing_status TEXT NOT NULL,
            validation_details_json TEXT,
            sha256 TEXT,
            FOREIGN KEY(owner_user_id) REFERENCES users(user_id) ON DELETE RESTRICT,
            FOREIGN KEY(participant_id) REFERENCES participants(participant_id) ON DELETE RESTRICT,
            FOREIGN KEY(session_id) REFERENCES assessment_sessions(session_id) ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS idx_uploaded_assets_session ON uploaded_assets(session_id, modality, uploaded_at);
        CREATE TABLE IF NOT EXISTS focus_checkpoints (
            attempt_id TEXT PRIMARY KEY,
            assessment_id TEXT NOT NULL UNIQUE REFERENCES assessment_sessions(session_id) ON DELETE CASCADE,
            version TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
            events_json TEXT NOT NULL DEFAULT '[]', elapsed_ms INTEGER NOT NULL DEFAULT 0,
            interrupted INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS multimodal_intake (
            session_id TEXT PRIMARY KEY REFERENCES assessment_sessions(session_id) ON DELETE CASCADE,
            subject TEXT NOT NULL, age REAL NOT NULL, sex_male INTEGER NOT NULL, use TEXT NOT NULL,
            email_delivery TEXT NOT NULL DEFAULT 'disabled', revision INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS amfn_behavior_sources (
            source_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            assessment_date TEXT NOT NULL, record_json TEXT NOT NULL, evidence_json TEXT NOT NULL,
            pdf_sha256 TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_amfn_source_pdf ON amfn_behavior_sources(owner_user_id, pdf_sha256);
        CREATE TABLE IF NOT EXISTS amfn_behavior_grants (
            session_id TEXT NOT NULL REFERENCES assessment_sessions(session_id) ON DELETE CASCADE,
            source_id TEXT NOT NULL REFERENCES amfn_behavior_sources(source_id) ON DELETE CASCADE,
            eeg_asset_id TEXT NOT NULL, mri_asset_id TEXT NOT NULL,
            site_acquisition TEXT NOT NULL, association_json TEXT NOT NULL, selected INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (session_id, source_id)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_amfn_selected ON amfn_behavior_grants(session_id) WHERE selected=1;
        CREATE TABLE IF NOT EXISTS analysis_runs (
            run_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            status TEXT NOT NULL,
            model_version TEXT,
            started_at TEXT NOT NULL,
            completed_at TEXT,
            result_json TEXT,
            FOREIGN KEY(owner_user_id) REFERENCES users(user_id) ON DELETE RESTRICT,
            FOREIGN KEY(participant_id) REFERENCES participants(participant_id) ON DELETE RESTRICT,
            FOREIGN KEY(session_id) REFERENCES assessment_sessions(session_id) ON DELETE RESTRICT
        );
        CREATE TABLE IF NOT EXISTS report_jobs (
            job_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, owner_user_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL, inputs_json TEXT NOT NULL, created_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued', lease_until REAL DEFAULT 0,
            report_id TEXT, error TEXT, email_status TEXT NOT NULL DEFAULT 'pending',
            email_attempts INTEGER NOT NULL DEFAULT 0, next_email_at REAL DEFAULT 0,
            UNIQUE(session_id, fingerprint),
            FOREIGN KEY(session_id) REFERENCES assessment_sessions(session_id)
        );
        CREATE TABLE IF NOT EXISTS classification_reports (
            report_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL UNIQUE,
            owner_user_id TEXT NOT NULL,
            participant_id TEXT NOT NULL,
            session_id TEXT NOT NULL,
            model_version TEXT NOT NULL,
            created_at TEXT NOT NULL,
            report_json TEXT NOT NULL,
            FOREIGN KEY(run_id) REFERENCES analysis_runs(run_id) ON DELETE RESTRICT,
            FOREIGN KEY(owner_user_id) REFERENCES users(user_id) ON DELETE RESTRICT,
            FOREIGN KEY(participant_id) REFERENCES participants(participant_id) ON DELETE RESTRICT,
            FOREIGN KEY(session_id) REFERENCES assessment_sessions(session_id) ON DELETE RESTRICT
        );
        CREATE INDEX IF NOT EXISTS idx_classification_reports_owner ON classification_reports(owner_user_id, created_at);
        CREATE TABLE IF NOT EXISTS behavioral_sessions (
            session_id TEXT PRIMARY KEY,
            participant_id TEXT NOT NULL,
            task_version TEXT NOT NULL,
            age_band TEXT NOT NULL DEFAULT 'unspecified',
            status TEXT NOT NULL CHECK(status IN ('completed','incomplete','not_passed')),
            started_at TEXT NOT NULL,
            completed_at TEXT,
            payload_json TEXT NOT NULL,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            owner_user_id TEXT,
            assessment_session_id TEXT
        );
    """)
    profile_columns = {row[1] for row in connection.execute("PRAGMA table_info(guided_profiles)")}
    if "workspace_role" not in profile_columns:
        connection.execute("ALTER TABLE guided_profiles ADD COLUMN workspace_role TEXT NOT NULL DEFAULT 'personal'")
    source_columns = {row[1] for row in connection.execute("PRAGMA table_info(amfn_behavior_sources)")}
    for name, sql_type in (("issued_pdf", "BLOB"), ("issued_pdf_sha256", "TEXT"), ("recordings_json", "TEXT"),
                           ("encoded_sex", "INTEGER"), ("acquisition", "TEXT"), ("issuer", "TEXT"), ("expires_at", "INTEGER")):
        if name not in source_columns:
            connection.execute(f"ALTER TABLE amfn_behavior_sources ADD COLUMN {name} {sql_type}")
    job_columns = {row[1] for row in connection.execute("PRAGMA table_info(report_jobs)")}
    for name, definition in (("kind", "TEXT NOT NULL DEFAULT 'descriptive'"),
                             ("phase", "TEXT"), ("email_delivery", "TEXT NOT NULL DEFAULT 'disabled'")):
        if name not in job_columns:
            connection.execute(f"ALTER TABLE report_jobs ADD COLUMN {name} {definition}")
    if "email_delivery" not in job_columns:
        connection.execute("""UPDATE report_jobs SET email_status='disabled'
            WHERE email_delivery='disabled' AND email_status IN ('pending','sending')""")
    from report_lifecycle import ensure_schema
    ensure_schema(connection)
    behavioral_columns = {row[1] for row in connection.execute("PRAGMA table_info(behavioral_sessions)")}
    session_columns = {row[1] for row in connection.execute("PRAGMA table_info(assessment_sessions)")}
    asset_columns = {row[1] for row in connection.execute("PRAGMA table_info(uploaded_assets)")}
    if asset_columns and "validation_details_json" not in asset_columns:
        connection.execute("ALTER TABLE uploaded_assets ADD COLUMN validation_details_json TEXT")
    if asset_columns and "sha256" not in asset_columns:
        connection.execute("ALTER TABLE uploaded_assets ADD COLUMN sha256 TEXT")
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_upload_asset_hash ON uploaded_assets(session_id,modality,sha256) WHERE sha256 IS NOT NULL")
    if session_columns:
        if "analysis_type" not in session_columns:
            connection.execute("ALTER TABLE assessment_sessions ADD COLUMN analysis_type TEXT CHECK(analysis_type IN ('multimodal','cognitive'))")
        if "consent_status" not in session_columns:
            connection.execute("ALTER TABLE assessment_sessions ADD COLUMN consent_status TEXT NOT NULL DEFAULT 'pending'")
        if "consent_recorded_at" not in session_columns:
            connection.execute("ALTER TABLE assessment_sessions ADD COLUMN consent_recorded_at TEXT")
        if "consent_data_json" not in session_columns:
            connection.execute("ALTER TABLE assessment_sessions ADD COLUMN consent_data_json TEXT")
    if behavioral_columns:
        if "cognitive_pdf" not in behavioral_columns:
            connection.execute("ALTER TABLE behavioral_sessions ADD COLUMN cognitive_pdf BLOB")
        if "owner_user_id" not in behavioral_columns:
            connection.execute("ALTER TABLE behavioral_sessions ADD COLUMN owner_user_id TEXT")
        if "assessment_session_id" not in behavioral_columns:
            connection.execute("ALTER TABLE behavioral_sessions ADD COLUMN assessment_session_id TEXT")
        # Historical task records remain untouched and intentionally unattached. Ownership is
        # carried forward only so the original account can still retrieve its own legacy rows.
        connection.execute("""UPDATE behavioral_sessions SET owner_user_id=(
            SELECT user_id FROM users WHERE users.participant_id=behavioral_sessions.participant_id
        ) WHERE owner_user_id IS NULL""")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_behavioral_sessions_owner ON behavioral_sessions(owner_user_id, created_at)")
    connection.execute("INSERT OR IGNORE INTO schema_migrations (version,applied_at) VALUES (?,?)", ("researcher-participant-session-v1", int(time.time())))
    connection.execute("INSERT OR IGNORE INTO schema_migrations (version,applied_at) VALUES (?,?)", ("guided-assessment-consent-v2", int(time.time())))
    connection.commit()
    return connection


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return f"{salt.hex()}:{hashlib.pbkdf2_hmac('sha256', password.encode(), salt, 310_000).hex()}"


def signing_secret() -> str:
    secret = os.getenv("AUTH_TOKEN_SECRET", "").strip()
    if not secret or secret.startswith("replace-with-"):
        raise HTTPException(503, "The account service needs a private session signing key.")
    return secret


def token_for(email: str, user_id: str, legacy_participant_id: str, version: int = 0) -> str:
    secret = signing_secret().encode()
    payload = json.dumps({"email": email, "user_id": user_id, "participant_id": legacy_participant_id,
                          "version": version, "sid": secrets.token_urlsafe(24),
                          "expires": int(time.time()) + SESSION_TTL}, separators=(",", ":")).encode()
    encoded = base64.urlsafe_b64encode(payload).rstrip(b"=")
    signature = hmac.new(secret, encoded, hashlib.sha256).digest()
    return encoded.decode() + "." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode()


def _session_claims(token):
    if len(token) > 4096:
        return None
    try:
        encoded, signed = token.split(".", 1)
        signature = base64.urlsafe_b64decode(signed + "=" * (-len(signed) % 4))
        canonical = base64.urlsafe_b64encode(signature).rstrip(b"=").decode()
        expected = hmac.new(signing_secret().encode(), encoded.encode(), hashlib.sha256).digest()
        if signed != canonical or not hmac.compare_digest(signature, expected):
            return None
        payload = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
        return payload if int(payload["expires"]) > int(time.time()) else None
    except (ValueError, TypeError, KeyError, binascii.Error):
        return None


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def user_from_token(token: str):
    payload = _session_claims(token)
    if not payload:
        return None
    sql = """SELECT email,name,participant_id,user_id,role,auth_version
            FROM users WHERE email=? AND email_verified=1 AND auth_version=?
            AND NOT EXISTS (SELECT 1 FROM revoked_auth_sessions WHERE token_hash=?)"""
    args = (payload.get("email"), payload.get("version", 0), _token_hash(token))
    from turso_adapter import probe_factory, Connection
    batched = False
    if probe_factory.get() is Connection:
        # One read-only pipeline, including PRAGMA verification and stream close.
        # Re-check verification, auth version and revocation on EVERY request.
        from turso_adapter import Cursor
        from turso_probe import Stream, encode
        def stmt(query, values=()):
            return {'type':'execute','stmt':{'sql':query,'args':[encode(v) for v in values],'want_rows':True}}
        try:
            with Stream(reuse_auth_client=True) as stream:
                responses=stream.request([stmt('PRAGMA foreign_keys=ON'),stmt('PRAGMA foreign_keys'),stmt(sql,args),{'type':'close'}])
                if Cursor(responses[1]['result'],False).fetchone()[0]!=1:
                    raise sqlite3.OperationalError('foreign keys not enforced')
                user=Cursor(responses[2]['result'],False).fetchone()
            batched=True
        except Exception:
            # Read only, no authorization cached or inferred on failure.
            # Fall back to the original guarded lookup if batching is unsupported.
            pass
    if not batched:
        connection = db()
        try:
            user = connection.execute(sql,args).fetchone()
        finally:
            connection.close()
    if not user:
        return None
    if payload.get("user_id"):
        return user if user["user_id"] == payload["user_id"] else None
    return user if user["participant_id"] == payload.get("participant_id") else None


def account_response(user, is_new, token=None):
    return {
        "token": token or token_for(user["email"], user["user_id"], user["participant_id"], user["auth_version"]),
        "email": user["email"], "name": user["name"], "userId": user["user_id"],
        "role": user["role"] or "researcher", "isNewUser": is_new,
    }


def _digest(purpose, email, kind, value):
    secret = os.getenv("AUTH_EMAIL_OTP_SECRET") or signing_secret()
    return hmac.new(secret.encode(), f"{purpose}:{kind}:{email}:{value}".encode(), hashlib.sha256).hexdigest()


def _send_auth_code(email, code, purpose):
    reset = purpose == "reset"
    title = "Reset your AttenDx password" if reset else "Verify your email address"
    message = EmailMessage()
    message["To"] = email
    message["Subject"] = "Your AttenDx password reset code" if reset else "Your AttenDx verification code"
    message.set_content(f"Your AttenDx code is {code}. It expires in 10 minutes. If you did not request it, you can ignore this email.")
    add_branded_body(message, title,
                     f'<p>Enter this code in AttenDx.</p><p style="font-size:28px;letter-spacing:5px;font-weight:bold">{code}</p>'
                     '<p>The code expires in 10 minutes. If you did not request it, you can ignore this email.</p>')
    send_email(message)


def send_email(message: EmailMessage):
    from mail_delivery import DeliveryUncertain
    transmitting = False
    transport = os.getenv("ATTENDX_MAIL_TRANSPORT", "smtp").strip().lower()
    if transport == "gmail_api":
        from gmail_transport import send_gmail
        return send_gmail(message)
    if transport != "smtp":
        raise HTTPException(503, "Email delivery is not configured on this server.")
    host = os.getenv("SMTP_HOST", "").strip()
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()
    sender = os.getenv("SMTP_FROM_EMAIL", username).strip()
    if not all((host, sender)) or bool(username) != bool(password):
        raise HTTPException(status_code=503, detail="Email verification is not configured on this server. Contact the administrator.")
    use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() in {"1", "true", "yes", "on"}
    try:
        port = int(os.getenv("SMTP_PORT", "587"))
        message["From"] = sender
        context = ssl.create_default_context()
        if use_tls and port == 465:
            with smtplib.SMTP_SSL(host, port, context=context, timeout=15) as server:
                if username:
                    server.login(username, password)
                transmitting = True
                server.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                if use_tls:
                    server.ehlo()
                    server.starttls(context=context)
                    server.ehlo()
                if username:
                    server.login(username, password)
                transmitting = True
                server.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as error:
        if transmitting and isinstance(error, (OSError, smtplib.SMTPServerDisconnected)) and not isinstance(error, smtplib.SMTPResponseException):
            raise DeliveryUncertain() from None
        log.warning("Mail delivery failed (%s, SMTP status %s)", type(error).__name__, getattr(error, "smtp_code", None))
        raise HTTPException(503, "Email could not be sent. Please try again shortly.") from error


def _normalize_email(value):
    email = value.strip().lower()
    if not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email) or any(ord(char) < 32 for char in email):
        raise HTTPException(422, "Enter a valid email address.")
    return email


def _validate_new_password(password):
    if (not 8 <= len(password) <= 128
            or not re.search(r"[A-Z]", password) or not re.search(r"[0-9]", password)):
        raise HTTPException(400, "Use 8 to 128 characters, including at least one uppercase letter and one number.")


def _rate_limit(connection, kind, subject, maximum, window, now):
    bucket = _digest("rate", kind, "bucket", subject)
    connection.execute("DELETE FROM auth_rate_limits WHERE expires_at<=?", (now,))
    row = connection.execute("SELECT attempts,expires_at FROM auth_rate_limits WHERE bucket=?", (bucket,)).fetchone()
    if row and row["attempts"] >= maximum:
        connection.commit()
        raise HTTPException(429, "Too many attempts. Try again later.", headers={"Retry-After": str(row["expires_at"] - now)})
    connection.execute("""INSERT INTO auth_rate_limits VALUES (?,1,?)
        ON CONFLICT(bucket) DO UPDATE SET attempts=attempts+1""", (bucket, now + window))
    return bucket


def _deliver_code(email, code, purpose, challenge_hash):
    try:
        _send_auth_code(email, code, purpose)
    except HTTPException:
        log.warning("Account code email could not be delivered (%s)", purpose)
        connection = db()
        try:
            connection.execute("DELETE FROM auth_email_challenges WHERE purpose=? AND email=? AND challenge_hash=? AND verification_hash IS NULL",
                               (purpose, email, challenge_hash))
            connection.commit()
        finally:
            connection.close()
        raise


def _deliver_signup_code(email, code, challenge_hash):
    try:
        _deliver_code(email, code, "signup", challenge_hash)
    except HTTPException:
        # Signup acknowledges eligible requests before SMTP runs.
        pass


def ensure_signup_capacity(connection):
    # Run inside the same write transaction as signup; no check-then-insert race.
    if connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 20:
        raise HTTPException(403, "The 20-account testing capacity is full. Contact the AttenDx team.")

def _issue_code(email, purpose, client, background_tasks=None):
    signing_secret()
    now = int(time.time())
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        _rate_limit(connection, f"{purpose}:send:ip", client, 30, 900, now)
        user = connection.execute("SELECT email_verified FROM users WHERE lower(trim(email))=?", (email,)).fetchone()
        if purpose == "signup" and user is None:
            ensure_signup_capacity(connection)
        if purpose == "signup" and user is not None:
            connection.commit()  # Count rejected attempts toward the signup rate limit.
            raise HTTPException(409, "An account with this email already exists. Please sign in.")
        row = connection.execute("SELECT sent_at,code_hash FROM auth_email_challenges WHERE purpose=? AND email=?", (purpose, email)).fetchone()
        if row and now - row["sent_at"] < RESEND_DELAY:
            connection.commit()
            raise HTTPException(429, "Please wait before requesting another code.",
                                headers={"Retry-After": str(RESEND_DELAY - (now - row["sent_at"]))})
        challenge = secrets.token_urlsafe(32)
        challenge_hash = _digest(purpose, email, "challenge", challenge)
        eligible = purpose == "signup" or bool(user and user["email_verified"])
        code = f"{secrets.randbelow(1_000_000):06d}" if eligible else None
        code_hash = _digest(purpose, email, "code", code) if eligible else None
        if eligible and row and hmac.compare_digest(code_hash, row["code_hash"] or ""):
            code = f"{(int(code) + secrets.randbelow(999_999) + 1) % 1_000_000:06d}"
            code_hash = _digest(purpose, email, "code", code)
        connection.execute("""INSERT INTO auth_email_challenges
            (purpose,email,challenge_hash,code_hash,sent_at,code_expires_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(purpose,email) DO UPDATE SET challenge_hash=excluded.challenge_hash,
            code_hash=excluded.code_hash,sent_at=excluded.sent_at,code_expires_at=excluded.code_expires_at,
            attempts=0,verification_hash=NULL,verification_expires_at=NULL""",
            (purpose, email, challenge_hash, code_hash,
             now, now + CODE_TTL))
        connection.commit()
        if eligible:
            if background_tasks is not None:
                background_tasks.add_task(_deliver_signup_code, email, code, challenge_hash)
            else:
                _deliver_code(email, code, purpose, challenge_hash)
        elapsed = int(time.time()) - now
        return {"email": email, "challenge": challenge, "resendAvailableIn": max(0, RESEND_DELAY - elapsed),
                "codeExpiresIn": max(0, CODE_TTL - elapsed),
                "message": "Check your inbox for a code if the address can be verified."}
    finally:
        connection.close()


def _verify_code(request, purpose, client):
    email = _normalize_email(request.email)
    now = int(time.time())
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        _rate_limit(connection, f"{purpose}:verify:ip", client, 100, 900, now)
        row = connection.execute("SELECT * FROM auth_email_challenges WHERE purpose=? AND email=?", (purpose, email)).fetchone()
        invalid = HTTPException(400, "The code is invalid or expired. Check it or request a new code.")
        if not row or not hmac.compare_digest(row["challenge_hash"], _digest(purpose, email, "challenge", request.challenge)):
            connection.commit()
            raise invalid
        if row["attempts"] >= CODE_ATTEMPTS:
            connection.commit()
            raise HTTPException(429, "Too many incorrect codes. Request a new code to continue.")
        if now >= row["code_expires_at"]:
            connection.commit()
            raise HTTPException(400, "This code has expired. Request a new code to continue.")
        if row["verification_hash"]:
            connection.commit()
            raise invalid
        if not row["code_hash"] or not hmac.compare_digest(row["code_hash"], _digest(purpose, email, "code", request.code)):
            connection.execute("UPDATE auth_email_challenges SET attempts=attempts+1 WHERE purpose=? AND email=?", (purpose, email))
            connection.commit()
            raise invalid
        token = secrets.token_urlsafe(32)
        connection.execute("""UPDATE auth_email_challenges SET verification_hash=?,verification_expires_at=?
            WHERE purpose=? AND email=?""", (_digest(purpose, email, "verified", token), now + VERIFIED_TTL, purpose, email))
        connection.commit()
        return {"email": email, "verificationToken": token}
    finally:
        connection.close()


def _client_ip(request):
    return request.client.host if request and request.client else "local"


@router.post("/signup/request-code")
@router.post("/signup/resend-code")
def request_signup_code(body: EmailOnlyRequest, request: Request, background_tasks: BackgroundTasks):
    return _issue_code(_normalize_email(body.email), "signup", _client_ip(request), background_tasks)


@router.post("/signup/verify-code")
def verify_signup_code(body: EmailCodeRequest, request: Request):
    return _verify_code(body, "signup", _client_ip(request))


@router.post("/password-reset/request-code")
@router.post("/password-reset/resend-code")
def request_reset_code(body: EmailOnlyRequest, request: Request):
    return _issue_code(_normalize_email(body.email), "reset", _client_ip(request))


@router.post("/password-reset/verify-code")
def verify_reset_code(body: EmailCodeRequest, request: Request):
    return _verify_code(body, "reset", _client_ip(request))


def _require_verified(connection, purpose, email, token):
    row = connection.execute("""SELECT verification_hash,verification_expires_at FROM auth_email_challenges
        WHERE purpose=? AND email=?""", (purpose, email)).fetchone()
    if (not row or not row["verification_hash"] or row["verification_expires_at"] <= int(time.time())
            or not hmac.compare_digest(row["verification_hash"], _digest(purpose, email, "verified", token))):
        raise HTTPException(403, "Email verification expired. Request a new code and verify your address again.")


@router.post("/signup")
def signup(request: Credentials):
    email = _normalize_email(request.email)
    _validate_new_password(request.password)
    if not request.terms_accepted:
        raise HTTPException(400, "Accept the terms and conditions before creating an account.")
    signing_secret()
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        _require_verified(connection, "signup", email, request.verification_token)
        ensure_signup_capacity(connection)
        user = {"email": email, "name": request.name.strip() or email.split("@", 1)[0],
                "participant_id": "LEGACY-" + secrets.token_hex(4).upper(), "user_id": str(uuid.uuid4()),
                "role": request.role, "auth_version": 0}
        result = account_response(user, True)
        connection.execute("""INSERT INTO users (email,name,participant_id,password_hash,created_at,user_id,role,email_verified)
            VALUES (?,?,?,?,?,?,?,1)""", (email, user["name"], user["participant_id"], password_hash(request.password),
                                         int(time.time()), user["user_id"], user["role"]))
        connection.execute("DELETE FROM auth_email_challenges WHERE email=?", (email,))
        connection.commit()
        return result
    except sqlite3.IntegrityError as error:
        raise HTTPException(409, "An account could not be created. Try signing in or resetting your password.") from error
    finally:
        connection.close()


@router.post("/password-reset")
def reset_password(request: PasswordReset):
    email = _normalize_email(request.email)
    _validate_new_password(request.password)
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        _require_verified(connection, "reset", email, request.verification_token)
        updated = connection.execute("""UPDATE users SET password_hash=?,auth_version=auth_version+1
            WHERE lower(trim(email))=? AND email_verified=1""", (password_hash(request.password), email)).rowcount
        if updated != 1:
            raise HTTPException(403, "Email verification expired. Request a new code.")
        connection.execute("DELETE FROM auth_email_challenges WHERE email=?", (email,))
        updated_owner = connection.execute("SELECT user_id FROM users WHERE lower(trim(email))=?", (email,)).fetchone()
        connection.commit()
        from amoeba import revoke
        if updated_owner:
            revoke(updated_owner["user_id"])
        return {"message": "Your password was reset. Sign in with your new password."}
    finally:
        connection.close()


def _signin(body, client):
    email = body.email.strip().lower()
    now = int(time.time())
    connection = db()
    try:
        connection.execute("BEGIN IMMEDIATE")
        _rate_limit(connection, "signin:ip", client, 100, 900, now)
        bucket = _rate_limit(connection, "signin:account", email, 12, 900, now)
        user = connection.execute("SELECT * FROM users WHERE lower(trim(email))=?", (email,)).fetchone()
        connection.commit()
        stored = user["password_hash"] if user else ""
        try:
            salt = bytes.fromhex(stored.split(":", 1)[0]) if stored else bytes(16)
        except ValueError:
            salt = bytes(16)
        matches = hmac.compare_digest(password_hash(body.password, salt), stored)
        if not (user and matches and user["email_verified"]):
            raise HTTPException(401, "Email or password is incorrect.")
        result = account_response(user, False)
        connection.execute("DELETE FROM auth_rate_limits WHERE bucket=?", (bucket,))
        connection.commit()
        return result
    finally:
        connection.close()


@router.post("/signin")
def signin(body: Credentials, request: Request = None):
    return _signin(body, _client_ip(request))


def _bearer(authorization):
    scheme, _, token = (authorization or "").partition(" ")
    return token if scheme.lower() == "bearer" else ""


@router.get("/session")
def restore_session(authorization: str | None = Header(default=None)):
    token = _bearer(authorization)
    user = user_from_token(token) if token else None
    if not user:
        raise HTTPException(401, "Your saved session has expired. Please sign in again.")
    return account_response(user, False, token=token)


def _preference_owner(authorization):
    token = _bearer(authorization)
    user = user_from_token(token) if token else None
    if not user:
        raise HTTPException(401, "Your saved session has expired. Please sign in again.")
    return user["user_id"]


def _preference_response(connection, owner):
    row = _account_email_preference(connection, owner)
    if row is None:
        raise HTTPException(401, "Your saved session has expired. Please sign in again.")
    return {"enabled": bool(row["enabled"])}


@router.get("/assessment-email-preference")
def get_assessment_email_preference(response: Response, authorization: str | None = Header(default=None)):
    owner = _preference_owner(authorization)
    response.headers["Cache-Control"] = "no-store"
    connection = db()
    try:
        return _preference_response(connection, owner)
    finally:
        connection.close()


@router.put("/assessment-email-preference")
def put_assessment_email_preference(body: AssessmentEmailPreference, response: Response,
                                    authorization: str | None = Header(default=None)):
    owner = _preference_owner(authorization)
    response.headers["Cache-Control"] = "no-store"
    if body.migrate_legacy and body.enabled:
        raise HTTPException(422, "Only an existing disabled preference can be migrated.")
    connection = db()
    try:
        with connection:
            if body.migrate_legacy:
                # Preserve a deliberate server-side choice, including an explicit re-enable.
                connection.execute("""
                    INSERT INTO account_email_preferences (owner_user_id, enabled)
                    SELECT user_id, 0 FROM users WHERE user_id=? AND email_verified=1
                    ON CONFLICT(owner_user_id) DO NOTHING
                """, (owner,))
            else:
                connection.execute("""
                    INSERT INTO account_email_preferences (owner_user_id, enabled)
                    SELECT user_id, ? FROM users WHERE user_id=? AND email_verified=1
                    ON CONFLICT(owner_user_id) DO UPDATE SET enabled=excluded.enabled
                """, (int(body.enabled), owner))
            return _preference_response(connection, owner)
    finally:
        connection.close()


@router.post("/signout", status_code=204)
def signout(authorization: str | None = Header(default=None)):
    token = _bearer(authorization)
    claims = _session_claims(token) if token else None
    if claims:
        connection = db()
        try:
            connection.execute("DELETE FROM revoked_auth_sessions WHERE expires_at<=?", (int(time.time()),))
            connection.execute("INSERT OR IGNORE INTO revoked_auth_sessions VALUES (?,?)", (_token_hash(token), int(claims["expires"])))
            connection.commit()
            from amoeba import revoke
            if claims.get("user_id") and claims.get("sid"):
                revoke(claims["user_id"], claims["sid"])
        finally:
            connection.close()
    return Response(status_code=204)
