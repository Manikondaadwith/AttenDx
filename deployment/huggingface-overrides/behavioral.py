"""Versioned task records linked to researcher-owned assessment sessions."""
import json
import logging
import sqlite3
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from auth import db as account_db, user_from_token

router = APIRouter(prefix="/api/behavioral-sessions", tags=["behavioral assessments"])


def connection():
    conn = account_db()
    from turso_adapter import probe_factory
    if probe_factory.get() is not None:
        # Remote schema initialized and verified before use. Never run DDL on requests.
        return conn
    conn.execute("""CREATE TABLE IF NOT EXISTS behavioral_sessions (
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
    )""")
    columns = {row[1] for row in conn.execute("PRAGMA table_info(behavioral_sessions)")}
    if "owner_user_id" not in columns:
        conn.execute("ALTER TABLE behavioral_sessions ADD COLUMN owner_user_id TEXT")
    if "assessment_session_id" not in columns:
        conn.execute("ALTER TABLE behavioral_sessions ADD COLUMN assessment_session_id TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_behavioral_sessions_owner ON behavioral_sessions(owner_user_id, created_at)")
    return conn


def current_user(authorization: str | None):
    scheme, _, token = (authorization or "").partition(" ")
    user = user_from_token(token) if scheme.lower() == "bearer" and token else None
    if not user:
        raise HTTPException(status_code=401, detail="Sign in to save behavioral assessment data.")
    return user


class BehavioralSession(BaseModel):
    session_id: str = Field(min_length=1, max_length=80)
    assessment_session_id: str = Field(min_length=1, max_length=80)
    participant_id: str = Field(min_length=5, max_length=32)
    task_version: str = Field(min_length=1, max_length=80)
    status: str = Field(pattern=r"^(completed|incomplete|not_passed)$")
    started_at: str
    completed_at: str | None = None
    data: dict[str, Any]
    checkpoint_revision: int | None = None


@router.post("")
def save_session(request: BehavioralSession, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    from report_jobs import FOCUS_VERSION, LIVE_FOCUS_VERSIONS, RESEARCH_FOCUS_VERSION, complete_tasks
    if request.task_version in (FOCUS_VERSION, *LIVE_FOCUS_VERSIONS) and request.status == "completed":
        if not request.completed_at or not complete_tasks(request.data, request.task_version):
            raise HTTPException(422, "The three-task record is incomplete. Start a new assessment.")
        from cognitive_statistics import summarize
        request.data.pop("features", None)
        request.data.pop("experimental", None)
        events = request.data["events"]
        request.data["task_summaries"] = summarize(events)
        request.data["metadata"] = {"valid_trials": len(events), "scoring": "descriptive",
                                    "model_compatible": False, "response_times": "browser_monotonic_ms"}
    encoded = json.dumps(request.data, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode("utf-8")) > 2_000_000:
        raise HTTPException(status_code=413, detail="Assessment record is too large to save.")
    now = int(time.time())
    conn = connection()
    try:
        conn.execute("BEGIN IMMEDIATE")
        assessment = conn.execute("SELECT participant_id,consent_status,analysis_type,consent_data_json FROM assessment_sessions WHERE session_id=? AND owner_user_id=?", (request.assessment_session_id, user["user_id"])).fetchone()
        if not assessment or assessment["participant_id"] != request.participant_id:
            raise HTTPException(status_code=404, detail="The selected participant assessment session was not found in this account.")
        if assessment["consent_status"] != "acknowledged":
            raise HTTPException(status_code=409, detail="Participant acknowledgement must be recorded before starting behavioral tasks.")
        if assessment["analysis_type"] == "multimodal":
            from multimodal import require_cognitive_intake
            require_cognitive_intake(conn, request.assessment_session_id, user["user_id"])
        prior = conn.execute("SELECT owner_user_id,assessment_session_id,status,payload_json FROM behavioral_sessions WHERE session_id=?", (request.session_id,)).fetchone()
        if prior and (prior["owner_user_id"] != user["user_id"] or prior["assessment_session_id"] != request.assessment_session_id):
            raise HTTPException(status_code=409, detail="Task data belongs to another assessment session.")
        if prior and prior["status"] == "completed":
            return {"saved": True, "task_session_id": request.session_id, "assessment_session_id": request.assessment_session_id,
                    "status": "completed", "task_summaries": json.loads(prior["payload_json"]).get("task_summaries")}
        if request.task_version in LIVE_FOCUS_VERSIONS:
            from focus_checkpoints import owned_checkpoint
            checkpoint = owned_checkpoint(conn, request.session_id, user["user_id"])
            if (request.status != "completed" or checkpoint["assessment_id"] != request.assessment_session_id
                    or checkpoint["revision"] != request.checkpoint_revision or checkpoint["version"] != request.task_version):
                raise HTTPException(409, "This unfinished assessment changed. Reopen it to continue.")
            if json.loads(checkpoint["events_json"]) != request.data.get("events"):
                raise HTTPException(409, "Save the completed task checkpoint before generating the report.")
        if prior and request.task_version == FOCUS_VERSION and request.status == "incomplete":
            saved = json.loads(prior["payload_json"])
            saved_count = len(saved.get("events") or [])
            incoming_count = len(request.data.get("events") or [])
            if saved_count > incoming_count or (saved_count == incoming_count
                    and not request.data.get("metadata", {}).get("interrupted")):
                return {"saved": True, "task_session_id": request.session_id,
                        "assessment_session_id": request.assessment_session_id, "status": "incomplete"}
        if request.task_version == RESEARCH_FOCUS_VERSION and request.status == "completed":
            from research_behavior import summarize_research
            intake = conn.execute("SELECT age FROM multimodal_intake WHERE session_id=?", (request.assessment_session_id,)).fetchone()
            request.data["experimental"] = summarize_research(request.data.get("events") or [], intake["age"] if intake else None)
            encoded = json.dumps(request.data,separators=(",",":"),allow_nan=False)
        conn.execute("""INSERT INTO behavioral_sessions
            (session_id,participant_id,task_version,age_band,status,started_at,completed_at,payload_json,created_at,updated_at,owner_user_id,assessment_session_id)
            VALUES (?,?,?,'unspecified',?,?,?,?,?,?,?,?)
            ON CONFLICT(session_id) DO UPDATE SET task_version=excluded.task_version,status=excluded.status,
            completed_at=excluded.completed_at,payload_json=excluded.payload_json,updated_at=excluded.updated_at""",
            (request.session_id, request.participant_id, request.task_version, request.status, request.started_at,
             request.completed_at, encoded, now, now, user["user_id"], request.assessment_session_id))
        session_status = "behavior_completed" if request.status == "completed" else "behavior_incomplete" if request.status == "incomplete" else "in_progress"
        conn.execute("UPDATE assessment_sessions SET status=?,updated_at=? WHERE session_id=? AND owner_user_id=?", (session_status, now, request.assessment_session_id, user["user_id"]))
        if request.task_version in LIVE_FOCUS_VERSIONS:
            conn.execute("DELETE FROM focus_checkpoints WHERE attempt_id=?", (request.session_id,))
        if request.status == "completed" and (assessment["analysis_type"] == "cognitive"
                or request.task_version in LIVE_FOCUS_VERSIONS):
            from cognitive_reuse import render_cognitive_pdf
            if complete_tasks(request.data, request.task_version) and request.completed_at:
                try:
                    pdf = render_cognitive_pdf(request.assessment_session_id, request.session_id, request.data,
                                               request.completed_at, request.task_version)
                except Exception as exc:
                    # Keep the completed assessment intact. The independent mail
                    # worker and owner PDF endpoint can render a missing copy.
                    logging.getLogger("attendx.behavioral").warning(
                        "Cognitive PDF preparation deferred (%s)", type(exc).__name__)
                else:
                    conn.execute("""UPDATE behavioral_sessions SET cognitive_pdf=?
                        WHERE session_id=? AND owner_user_id=? AND cognitive_pdf IS NULL""",
                                 (pdf, request.session_id, user["user_id"]))
                if assessment["analysis_type"] == "cognitive":
                    from cognitive_mail import enqueue_cognitive_mail
                    enqueue_cognitive_mail(conn, request.assessment_session_id, request.session_id, user["user_id"], assessment["consent_data_json"])
            if assessment["analysis_type"] == "multimodal":
                from model3_intake import browser_proxies_enabled, select_source
                if browser_proxies_enabled():
                    select_source(conn, request.assessment_session_id, None)
        conn.commit()
        from report_jobs import wake_worker
        wake_worker()
    finally:
        conn.close()
    return {"saved": True, "task_session_id": request.session_id, "assessment_session_id": request.assessment_session_id,
            "status": request.status, "task_summaries": request.data.get("task_summaries")}


@router.get("")
def list_sessions(assessment_session_id: str | None = None, authorization: str | None = Header(default=None)):
    user = current_user(authorization)
    conn = connection()
    try:
        if assessment_session_id:
            owned = conn.execute("SELECT 1 FROM assessment_sessions WHERE session_id=? AND owner_user_id=?", (assessment_session_id, user["user_id"])).fetchone()
            if not owned:
                raise HTTPException(status_code=404, detail="Assessment session was not found.")
            rows = conn.execute("SELECT session_id,participant_id,task_version,status,started_at,completed_at,payload_json,assessment_session_id FROM behavioral_sessions WHERE owner_user_id=? AND assessment_session_id=? ORDER BY created_at DESC", (user["user_id"], assessment_session_id)).fetchall()
        else:
            rows = conn.execute("SELECT session_id,participant_id,task_version,status,started_at,completed_at,payload_json,assessment_session_id FROM behavioral_sessions WHERE owner_user_id=? ORDER BY created_at DESC", (user["user_id"],)).fetchall()
        return [{"session_id": row["session_id"], "participant_id": row["participant_id"], "task_version": row["task_version"], "status": row["status"], "started_at": row["started_at"], "completed_at": row["completed_at"], "assessment_session_id": row["assessment_session_id"], "data": json.loads(row["payload_json"])} for row in rows]
    finally:
        conn.close()
