"""Account onboarding and profile preferences."""
import time

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from auth import db
from participants import current_user

router = APIRouter(prefix="/api/onboarding", tags=["guided setup"])


class NameInput(BaseModel):
    name: str = Field(min_length=1, max_length=256)


class Setup(NameInput):
    tour_requested: bool = True


def display_name(value):
    name = value.strip()
    if not 1 <= len(name) <= 80:
        raise HTTPException(422, "Enter a display name between 1 and 80 characters.")
    return name


def setup_state(conn, owner):
    current = conn.execute("""SELECT users.name, workspace_onboarding.tour_requested
        FROM workspace_onboarding JOIN users ON users.user_id=workspace_onboarding.owner_user_id
        WHERE owner_user_id=?""", (owner,)).fetchone()
    if current:
        return {"complete": True, "profile": {"name": current["name"]},
                "tour_requested": bool(current["tour_requested"])}
    legacy = conn.execute(
        "SELECT name,workspace_role,participant_id,session_id FROM guided_profiles WHERE owner_user_id=?",
        (owner,),
    ).fetchone()
    if legacy:
        return {"complete": True, "profile": {"name": legacy["name"], "role": legacy["workspace_role"]},
                "tour_requested": False, "participant": {"participant_id": legacy["participant_id"]},
                "session_id": legacy["session_id"]}
    return {"complete": False}


@router.get("")
def get_setup(authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    conn = db()
    try:
        return setup_state(conn, owner)
    finally:
        conn.close()


@router.post("")
def finish_setup(request: Setup, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    name = display_name(request.name)
    conn = db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        state = setup_state(conn, owner)
        if not state["complete"]:
            conn.execute("UPDATE users SET name=? WHERE user_id=?", (name, owner))
            conn.execute("""INSERT INTO workspace_onboarding (owner_user_id,tour_requested,completed_at)
                VALUES (?,?,?)""", (owner, request.tour_requested, int(time.time())))
            state = setup_state(conn, owner)
        conn.commit()
        return state
    finally:
        conn.close()


@router.patch("/profile")
def update_profile(request: NameInput, authorization: str | None = Header(default=None)):
    owner = current_user(authorization)["user_id"]
    name = display_name(request.name)
    conn = db()
    try:
        with conn:
            conn.execute("UPDATE users SET name=? WHERE user_id=?", (name, owner))
            conn.execute("UPDATE guided_profiles SET name=? WHERE owner_user_id=?", (name, owner))
        return setup_state(conn, owner)
    finally:
        conn.close()
