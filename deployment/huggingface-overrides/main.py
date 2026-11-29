from pathlib import Path
from uuid import uuid4
import re
import json
import hashlib
import os
import shutil
from scientific_upload import inspect_bundle
import struct
import zlib
from contextlib import asynccontextmanager
from starlette.concurrency import run_in_threadpool
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv(BASE_DIR / ".env")

from report_jobs import start_worker, stop_worker
from datetime import datetime, timezone

from fastapi import FastAPI, UploadFile, File, HTTPException, Header, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from auth import db as account_db
from auth import router as auth_router
from onboarding import router as onboarding_router
from account_delete import router as account_delete_router
from behavioral import router as behavioral_router
from participants import router as participants_router, current_user as require_user
from focus_checkpoints import router as focus_checkpoints_router
from multimodal import FILE_FORMATS, require_recording_intake, router as multimodal_router
from file_validation import validate_research_file


# --------------------------------------------------
# Application setup
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app):
    account_db().close()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="NeuroScreen API",
    description="Backend for the AttenDx assessment platform",
    version="1.0.0"
)
@app.exception_handler(RequestValidationError)
async def validate_request(request: Request, error: RequestValidationError):
    if request.url.path.startswith(("/api/auth/", "/api/account/")):
        return JSONResponse({"detail": "Check the information you entered and try again."}, status_code=422)
    if request.url.path.startswith("/api/multimodal/"):
        return JSONResponse({"detail":"Check the assessment details and required permission confirmations."}, status_code=422)
    return await request_validation_exception_handler(request, error)


app.include_router(auth_router)
app.include_router(onboarding_router)
app.include_router(account_delete_router)
app.include_router(behavioral_router)
app.include_router(participants_router)
from report_visual_api import router as report_visual_router
app.include_router(report_visual_router)
app.include_router(multimodal_router)
app.include_router(focus_checkpoints_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        *[origin.strip().rstrip("/") for origin in os.getenv("ATTENDX_CORS_ORIGINS", "").split(",") if origin.strip()],
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"]
)


# --------------------------------------------------
# Storage settings
# --------------------------------------------------

UPLOAD_DIR = Path(os.getenv("ATTENDX_UPLOAD_DIR", BASE_DIR / "uploads"))

# Read server-only configuration from project/backend environment files.
# No provider credentials are sent to or bundled with the frontend.
from amoeba import router as amoeba_router
from amoeba_config import configure_from_env
configure_from_env()
app.include_router(amoeba_router)


MAX_FILE_SIZE = 200 * 1024 * 1024  # 200 MB

ALLOWED_EXTENSIONS = {
    ".csv",
    ".edf",
    ".set",
    ".mat",
    ".txt",
    ".json",
    ".nii",
    ".dcm",
    ".zip"
}

UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def valid_participant_id(participant_id: str) -> bool:
    """Allow letters, numbers, underscores and hyphens only."""
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{1,50}", participant_id))


# --------------------------------------------------
# Health check
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "NeuroScreen backend is running"
    }


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "message": "NeuroScreen backend connected successfully"
    }



# --------------------------------------------------
# EEG and MRI file upload
# --------------------------------------------------

@app.post("/api/uploads/{modality}")
async def upload_research_file(
    modality: str,
    session_id: str,
    file: UploadFile = File(...),
    authorization: str | None = Header(default=None),
    companions: list[UploadFile] = File(default=[]),
):
    if modality not in ["eeg", "mri"]:
        raise HTTPException(status_code=400, detail="Modality must be eeg or mri.")
    user = require_user(authorization)
    conn = account_db()
    try:
        session = conn.execute("SELECT participant_id,consent_status,analysis_type FROM assessment_sessions WHERE session_id=? AND owner_user_id=?", (session_id, user["user_id"])).fetchone()
        if not session:
            raise HTTPException(status_code=404, detail="Select a participant assessment session before uploading.")
        if session["analysis_type"] == "cognitive":
            raise HTTPException(status_code=409, detail="Recordings belong to multimodal analyses.")
        if session["consent_status"] != "acknowledged":
            raise HTTPException(status_code=409, detail="Participant acknowledgement must be recorded before uploading assessment files.")
        participant_id = session["participant_id"]
        revision = require_recording_intake(conn, session_id, user["user_id"], modality) if session["analysis_type"] == "multimodal" else None
    finally:
        conn.close()
    original_name = Path((file.filename or "").replace("\\", "/")).name[:255]
    if not original_name:
        raise HTTPException(status_code=400, detail="Choose a named file to upload.")
    suffixes = FILE_FORMATS[modality] if revision is not None or modality == "mri" else (".edf", ".bdf", ".set", ".mat")
    extension = next((suffix for suffix in suffixes if original_name.lower().endswith(suffix)), "")
    if revision is not None and not extension:
        await file.close()
        raise HTTPException(422, "Choose a supported file: " + ", ".join(suffixes) + ".")
    participant_folder = UPLOAD_DIR / modality / participant_id / session_id
    participant_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stored_name = f"{uuid4().hex}{extension or '.bin'}"
    bundle = None
    if revision is not None:
        bundle = participant_folder / uuid4().hex
        bundle.mkdir(mode=0o700)
        participant_folder = bundle
        stored_name = original_name
    destination = participant_folder / stored_name
    total_size = 0
    content_hash = hashlib.sha256()
    created = False
    try:
        fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        created = True
        with os.fdopen(fd, "wb") as output_file:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > MAX_FILE_SIZE:
                    raise HTTPException(status_code=413, detail="File is larger than the 200 MB upload limit.")
                output_file.write(chunk)
                content_hash.update(chunk)
        if not total_size:
            raise HTTPException(status_code=422, detail="This file is empty. Choose another file.")
        status = "received"
        validation_details = {"structural_validation": "not_performed", "scientific_qc": "not_run"}
        if extension:
            try:
                validation_details = await run_in_threadpool(validate_research_file, modality, destination, original_name)
                if bundle is not None:
                    validation_details.update(await run_in_threadpool(inspect_bundle, bundle, destination, companions))
                status = "passed"
            except (ValueError, OSError, EOFError, struct.error, zlib.error, OverflowError) as error:
                reason = str(error) if isinstance(error, ValueError) else "The file could not be read. Export the recording again and retry."
                if revision is not None:
                    raise HTTPException(422, reason) from error
                validation_details.update(structural_validation="failed", reason=reason)
        primary_hash = content_hash.hexdigest()
        digest = primary_hash
        if bundle is not None:
            validation_details["primary_sha256"] = primary_hash
            digest = hashlib.sha256(json.dumps([primary_hash, validation_details["sidecar_sha256"]], sort_keys=True).encode()).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        asset_id = str(uuid4())
        conn = account_db()
        try:
            conn.execute("BEGIN IMMEDIATE")
            if revision is not None:
                current_revision = require_recording_intake(conn, session_id, user["user_id"], modality)
                if current_revision != revision:
                    raise HTTPException(409, "The assessment inputs changed during the upload. Refresh and try again.")
            duplicate = conn.execute("SELECT original_filename FROM uploaded_assets WHERE session_id=? AND modality=? AND sha256=?", (session_id,modality,digest)).fetchone()
            if duplicate:
                raise HTTPException(status_code=409, detail="This file is already attached to this assessment session. Choose a different file or continue with the existing upload.")
            if revision is not None:
                conn.execute("""UPDATE uploaded_assets SET upload_status='superseded',processing_status='invalidated'
                    WHERE session_id=? AND modality=? AND upload_status='uploaded'""", (session_id, modality))
                conn.execute("UPDATE multimodal_intake SET revision=revision+1 WHERE session_id=?", (session_id,))
            conn.execute("""INSERT INTO uploaded_assets
                (asset_id,owner_user_id,participant_id,session_id,modality,original_filename,stored_filename,storage_path,content_type,size_bytes,uploaded_at,upload_status,validation_status,processing_status,validation_details_json,sha256)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,'uploaded',?,'pending',?,?)""",
                (asset_id,user["user_id"],participant_id,session_id,modality,original_name,stored_name,str(destination.relative_to(UPLOAD_DIR)),file.content_type or "application/octet-stream",total_size,now,status,json.dumps(validation_details),digest))
            conn.execute("UPDATE assessment_sessions SET status='inputs_pending', updated_at=? WHERE session_id=? AND owner_user_id=?", (int(datetime.now(timezone.utc).timestamp()), session_id, user["user_id"]))
            conn.commit()
        finally:
            conn.close()
    except HTTPException:
        if bundle is not None:
            shutil.rmtree(bundle,ignore_errors=True)
        elif created:
            destination.unlink(missing_ok=True)
        raise
    except Exception as error:
        if bundle is not None:
            shutil.rmtree(bundle,ignore_errors=True)
        elif created:
            destination.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail="Could not save the uploaded file and session record. Please retry.") from error
    finally:
        await file.close()
    return {"asset_id":asset_id,"status":"uploaded","message":"File received and linked to this session.","participant_id":participant_id,"session_id":session_id,"modality":modality,"filename":stored_name,"original_filename":original_name,"size_bytes":total_size,"uploaded_at":now,"upload_status":"uploaded","validation_status":status,"processing_status":"pending","validation_details":validation_details}


# --------------------------------------------------
# Run with:
# uvicorn main:app --reload
# --------------------------------------------------
