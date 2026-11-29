"""Authenticated task-boundary checkpoints for AttenDx Focus."""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
import time
from uuid import uuid4
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from auth import db
from behavioral import current_user
from report_jobs import LIVE_FOCUS_VERSIONS, SHORT_FOCUS_VERSION, focus_completed_tasks

router = APIRouter(prefix="/api/focus-checkpoints", tags=["cognitive recovery"])


def cutoff():
    # No prior unfinished-assessment policy exists. Use a finite, configurable default.
    return time.time() - max(1, int(os.getenv("ATTENDX_FOCUS_RETENTION_DAYS", "30"))) * 86400


def checkpoint_exists(conn, assessment_id):
    return bool(conn.execute("SELECT 1 FROM focus_checkpoints WHERE assessment_id=? AND updated_at>?",
                             (assessment_id, cutoff())).fetchone())


def purge(conn):
    conn.execute("DELETE FROM focus_checkpoints WHERE updated_at<=?", (cutoff(),))


def require_parent(conn, assessment_id, owner):
    session = conn.execute("SELECT * FROM assessment_sessions WHERE session_id=? AND owner_user_id=?",
                           (assessment_id, owner)).fetchone()
    if not session:
        raise HTTPException(404, "This assessment was not found.")
    if (session["analysis_type"] not in ("cognitive", "multimodal")
            or session["consent_status"] != "acknowledged" or session["status"] in ("cancelled", "completed")):
        raise HTTPException(409, "This assessment is no longer available for recording.")
    if session["analysis_type"] == "multimodal":
        from multimodal import require_cognitive_intake
        require_cognitive_intake(conn, assessment_id, owner)
    return session


def owned_checkpoint(conn, attempt_id, owner):
    row = conn.execute("""SELECT f.*, s.participant_id, s.analysis_type
        FROM focus_checkpoints f JOIN assessment_sessions s ON s.session_id=f.assessment_id
        WHERE f.attempt_id=? AND s.owner_user_id=? AND f.updated_at>?""", (attempt_id, owner, cutoff())).fetchone()
    if not row:
        raise HTTPException(404, "This unfinished assessment was not found.")
    if row["version"] not in LIVE_FOCUS_VERSIONS:
        raise HTTPException(409, "This assessment's protocol is unavailable.")
    return row


def summary(row, include_events=False):
    events = json.loads(row["events_json"])
    count = focus_completed_tasks(events, row["version"])
    if count is None:
        raise HTTPException(409, "The saved assessment could not be verified.")
    result = dict(attempt_id=row["attempt_id"], assessment_id=row["assessment_id"], participant_id=row["participant_id"],
                  mode=row["analysis_type"], version=row["version"], revision=row["revision"], completed_tasks=count,
                  elapsed_ms=row["elapsed_ms"], interrupted=bool(row["interrupted"]),
                  created_at=datetime.fromtimestamp(row["created_at"], timezone.utc).isoformat(),
                  updated_at=datetime.fromtimestamp(row["updated_at"], timezone.utc).isoformat())
    if include_events:
        result["events"] = events
    return result


class StartRequest(BaseModel):
    assessment_id: str = Field(min_length=1, max_length=80)
    protocol_version: Literal["attendx-focus-short-v2","attendx-focus-research-v3"] = SHORT_FOCUS_VERSION
    claim_new: bool = False


class ClaimRequest(BaseModel):
    revision: int = Field(ge=0)


class Snapshot(ClaimRequest):
    events: list[dict] = Field(max_length=130)
    elapsed_ms: int = Field(ge=0, le=86_400_000)
    interrupted: bool = False


@router.get("")
def list_checkpoints(authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        purge(conn)
        rows = conn.execute("""SELECT f.*,s.participant_id,s.analysis_type
            FROM focus_checkpoints f JOIN assessment_sessions s ON s.session_id=f.assessment_id
            WHERE s.owner_user_id=? AND f.version IN (?,?) AND s.consent_status='acknowledged'
            AND s.status NOT IN ('cancelled','completed') ORDER BY f.updated_at DESC,f.rowid DESC""",
            (owner, *LIVE_FOCUS_VERSIONS)).fetchall()
        return [summary(row) for row in rows]


@router.post("")
def start_checkpoint(body: StartRequest, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        purge(conn)
        require_parent(conn, body.assessment_id, owner)
        now = time.time()
        attempt = str(uuid4())
        created = conn.execute("""INSERT INTO focus_checkpoints (attempt_id,assessment_id,version,created_at,updated_at)
            VALUES (?,?,?,?,?) ON CONFLICT(assessment_id) DO NOTHING""",
            (attempt, body.assessment_id, body.protocol_version, now, now)).rowcount
        if not created:
            attempt = conn.execute("SELECT attempt_id FROM focus_checkpoints WHERE assessment_id=?",
                                   (body.assessment_id,)).fetchone()[0]
        if created and body.claim_new:
            conn.execute("UPDATE focus_checkpoints SET revision=revision+1 WHERE attempt_id=?",(attempt,))
        return dict(summary(owned_checkpoint(conn, attempt, owner), bool(created)), created=bool(created), claimed=bool(created and body.claim_new))


@router.post("/{attempt_id}/claim")
def claim_checkpoint(attempt_id: str, body: ClaimRequest, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = owned_checkpoint(conn, attempt_id, owner)
        require_parent(conn, row["assessment_id"], owner)
        if row["revision"] != body.revision:
            raise HTTPException(409, "This assessment changed in another tab. Refresh the unfinished assessment and try again.")
        conn.execute("UPDATE focus_checkpoints SET revision=revision+1,updated_at=? WHERE attempt_id=?",
                     (time.time(), attempt_id))
        return summary(owned_checkpoint(conn, attempt_id, owner), True)


@router.put("/{attempt_id}")
def save_checkpoint(attempt_id: str, body: Snapshot, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = owned_checkpoint(conn, attempt_id, owner)
        if focus_completed_tasks(body.events,row["version"]) is None:
            raise HTTPException(422, "Only complete task blocks can be saved.")
        require_parent(conn, row["assessment_id"], owner)
        if row["revision"] != body.revision:
            raise HTTPException(409, "This assessment is open in another tab.")
        previous = json.loads(row["events_json"])
        # A delayed unload request may arrive after a newer checkpoint.
        if len(body.events) < len(previous) and previous[:len(body.events)] == body.events:
            return summary(row)
        if body.events[:len(previous)] != previous:
            raise HTTPException(409, "The saved task measurements have changed.")
        conn.execute("""UPDATE focus_checkpoints SET events_json=?,elapsed_ms=MAX(elapsed_ms,?),
            interrupted=MAX(interrupted,?),updated_at=? WHERE attempt_id=?""",
            (json.dumps(body.events, allow_nan=False), body.elapsed_ms, int(body.interrupted), time.time(), attempt_id))
        return summary(owned_checkpoint(conn, attempt_id, owner))


@router.delete("/{attempt_id}", status_code=204)
def discard_checkpoint(attempt_id: str, revision: int = Query(ge=0), authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    with closing(db()) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = owned_checkpoint(conn, attempt_id, owner)
        if row["revision"] != revision:
            raise HTTPException(409, "This assessment changed in another tab. Refresh the list and try again.")
        conn.execute("DELETE FROM focus_checkpoints WHERE attempt_id=?", (attempt_id,))
        if row["analysis_type"] == "cognitive":
            conn.execute("""UPDATE assessment_sessions SET status='cancelled' WHERE session_id=?
                AND NOT EXISTS (SELECT 1 FROM behavioral_sessions WHERE assessment_session_id=? AND status='completed')""",
                (row["assessment_id"],row["assessment_id"]))
