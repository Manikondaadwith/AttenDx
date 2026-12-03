"""Authenticated, process-local AMOEBA conversations and reconnectable streams."""
import asyncio
from collections import deque
from dataclasses import dataclass, field
import json
import time
from typing import Literal
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from amoeba_context import (
    PRIVATE_TEXT, SYSTEM, is_status_question, local_report_answer,
    report_question_topics, status_answer, workspace_context,
)
from auth import _bearer, _session_claims, user_from_token

router = APIRouter(prefix="/api/amoeba", tags=["AMOEBA"])
CACHE = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
ACTIVE = {"thinking", "responding"}
OUTPUT_TOKENS = 6144
MAX_BYTES = 16_384
MAX_CONTEXT_BYTES = 48_000
MAX_TRANSCRIPT = 360_000
CONVERSATIONS = {}
REQUESTS = {}
provider = None


def configure(name, url, key, model):
    global provider
    provider = None
    parsed = urlparse(url or "")
    # Do not forward the existing key to an override host.
    if name == "groq" and parsed.scheme == "https" and parsed.netloc == "api.groq.com" and key and model:
        provider = (url, key, model)


@dataclass
class Conversation:
    expires_at: int
    loop: asyncio.AbstractEventLoop
    turns: list = field(default_factory=list)
    draft: str = ""
    draft_version: int = 0
    task: asyncio.Task | None = None
    expiry: asyncio.TimerHandle | None = None
    changed: asyncio.Event = field(default_factory=asyncio.Event)

    def notify(self):
        changed, self.changed = self.changed, asyncio.Event()
        changed.set()


def _discard(key):
    conversation = CONVERSATIONS.pop(key, None)
    if conversation:
        if conversation.expiry:
            conversation.expiry.cancel()
        if conversation.task and not conversation.task.done():
            conversation.task.cancel()
        conversation.notify()


def revoke(owner, sid=None):
    # Authentication endpoints run in worker threads. Mutation stays on the ASGI loop.
    for key, conversation in CONVERSATIONS.copy().items():
        if key[0] == owner and (sid is None or key[1] == sid) and not conversation.loop.is_closed():
            conversation.loop.call_soon_threadsafe(_discard, key)


def identity(authorization: str | None = Header(default=None)):
    token = _bearer(authorization)
    claims = _session_claims(token) if token else None
    user = user_from_token(token) if claims else None
    if not user or not claims.get("sid"):
        raise HTTPException(401, "Sign in again to use AMOEBA.")
    return (user["user_id"], claims["sid"]), int(claims["expires"])


def _public(turn):
    return {**{key: turn[key] for key in ("id", "question", "answer", "status", "notice")}, "page":turn.get("context",{}).get("page"), "view_id":turn.get("view_id"), "stage":turn.get("context",{}).get("stage")}


def _conversation(key, expires_at):
    conversation = CONVERSATIONS.get(key)
    if conversation is None:
        loop = asyncio.get_running_loop()
        conversation = Conversation(expires_at, loop)
        conversation.expiry = loop.call_later(max(0, expires_at - time.time()), _discard, key)
        CONVERSATIONS[key] = conversation
    return conversation


def _snapshot(conversation):
    return {"turns": [_public(turn) for turn in conversation.turns] if conversation else []}


@router.get("")
async def history(session=Depends(identity)):
    conversation = CONVERSATIONS.get(session[0])
    return JSONResponse({
        **_snapshot(conversation),
        "draft": conversation.draft if conversation else "",
        "draftVersion": conversation.draft_version if conversation else 0,
    }, headers=CACHE)


class TurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(default="", max_length=6000)
    route: str = Field(max_length=40)
    analysis_id: str | None = Field(default=None, max_length=80)
    resume_turn: str | None = Field(default=None, max_length=64)
    report_access: Literal["current", "compare"] | None = None
    ui_stage: str | None = Field(default=None,max_length=32)


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(max_length=6000)
    version: int = Field(ge=1, le=9_007_199_254_740_991)


async def parse_request(request, schema=TurnRequest, max_bytes=MAX_BYTES):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > max_bytes:
            raise HTTPException(413, "This message is too large.")
        raw.extend(chunk)
    try:
        return schema.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(422, "Check the message and try again.") from None


@router.put("/draft", status_code=204)
async def save_draft(request: Request, session=Depends(identity)):
    # Drafts remain in the login's temporary memory and never enter provider prompts.
    payload = await parse_request(request, DraftRequest, max_bytes=40_000)
    await run_in_threadpool(identity, request.headers.get("authorization"))
    conversation = _conversation(*session)
    if payload.version > conversation.draft_version:
        conversation.draft = payload.text
        conversation.draft_version = payload.version


def _limited(owner):
    now = time.monotonic()
    for key, hits in list(REQUESTS.items()):
        if not hits or now - hits[-1] >= 60:
            del REQUESTS[key]
    hits = REQUESTS.setdefault(owner, deque())
    while hits and now - hits[0] >= 60:
        hits.popleft()
    if len(hits) >= 10 or sum(bool(c.task and not c.task.done()) for c in CONVERSATIONS.values()) >= 8:
        raise HTTPException(429, "AMOEBA is busy. Try again shortly.", headers={"Retry-After": "30"})
    hits.append(now)


def _prompt(turns, turn):
    scope = turn["scope"]
    compatible = [row for row in turns if row is not turn
                  and not row.get("local_only")
                  and row["scope"] == scope
                  and row.get("view_id") == turn.get("view_id")
                  and row.get("context") == turn.get("context")
                  and (not row.get("report_access") or row["report_access"] == turn.get("report_access"))]
    kept = []
    used = 0
    for row in reversed(compatible):
        cost = len((row["question"] + row["answer"]).encode())
        if used + cost > MAX_CONTEXT_BYTES:
            break
        used += cost
        kept.append(row)
    omitted = compatible[:len(compatible) - len(kept)]
    notes = []
    if omitted:
        notes = [row["question"].splitlines()[0][:180] for row in omitted][-12:]
    instructions = SYSTEM + "\nVerified workspace status: " + json.dumps(turn["context"])
    if notes:
        instructions += "\nOlder turns are compacted. Relevant older questions remain visible in the transcript. Ask for clarification if needed."
    items = [{"role":"system", "content":instructions}]
    if notes:
        items.append({"role":"user", "content":"Earlier question topics (partial context): " + json.dumps(notes)})
    for row in reversed(kept):
        items.append({"role":"user", "content":row["question"]})
        if row["answer"]:
            items.append({"role":"assistant", "content":row["answer"]})
    items.append({"role":"user", "content":turn["question"]})
    if turn["answer"]:
        items.extend([
            {"role":"assistant", "content":turn["answer"].encode()[-48_000:].decode(errors="ignore")},
            {"role":"user", "content":"Continue from the exact stopping point without repeating the preceding text. Complete the original answer."},
        ])
    return items


class ProviderFailure(Exception):
    def __init__(self, status, notice):
        self.status, self.notice = status, notice


def _provider_failure(response):
    code = response.status_code
    if code == 429:
        return ProviderFailure("rate_limited", "The AI provider is rate limited. Try again shortly.")
    if code in (401, 403):
        return ProviderFailure("error", "The AI provider denied access. Check the server connection and credential permissions.")
    if code == 404:
        return ProviderFailure("error", "The configured AI model is unavailable.")
    if code == 400:
        return ProviderFailure("error", "The provider could not process this request. Try a shorter follow-up.")
    return ProviderFailure("error", "The AI provider is temporarily unavailable.")


async def _provider_events(messages):
    url, key, model = provider
    data = {"model":model, "messages":messages, "stream":True, "max_completion_tokens":OUTPUT_TOKENS}
    if model.startswith("openai/gpt-oss-"):
        data.update(reasoning_effort="low", include_reasoning=False)
    async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=10)) as client:
        async with client.stream("POST", url, json=data, headers={"Authorization": f"Bearer {key}", "Accept": "text/event-stream", "User-Agent": "AttenDx/1.0"}) as response:
            if response.status_code != 200:
                raise _provider_failure(response)
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                value = line[5:].strip()
                if value == "[DONE]":
                    return
                packet = json.loads(value)
                if packet.get("error"):
                    raise ProviderFailure("error", "The provider interrupted generation.")
                choices = packet.get("choices") or []
                if choices:
                    choice = choices[0]
                    yield (choice.get("delta") or {}).get("content") or "", choice.get("finish_reason")


async def _generate(conversation, turn):
    try:
        async with asyncio.timeout(160):
            for _ in range(2):
                finish = None
                async for text, reason in _provider_events(_prompt(conversation.turns, turn)):
                    if text:
                        turn["answer"] += text
                        turn["status"] = "responding"
                        conversation.notify()
                    if reason:
                        finish = reason
                if finish == "stop" and turn["answer"]:
                    turn["status"] = "complete"
                    return
                if finish != "length":
                    raise ProviderFailure("interrupted", "The answer did not finish. You can retry or continue.")
            turn.update(status="incomplete", notice="The provider reached its output limit. You can continue this answer.")
    except asyncio.CancelledError:
        turn.update(status="stopped", notice="Generation stopped.")
    except ProviderFailure as error:
        turn.update(status=error.status, notice=error.notice)
    except (TimeoutError, httpx.TimeoutException):
        turn.update(status="interrupted", notice="The provider timed out. You can retry or continue.")
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        turn.update(status="interrupted", notice="The connection to the provider was interrupted.")
    finally:
        conversation.notify()


@router.post("/turn", status_code=202)
async def start_turn(request: Request, session=Depends(identity)):
    key, expires_at = session
    payload = await parse_request(request)
    conversation = CONVERSATIONS.get(key)
    if conversation and conversation.task and not conversation.task.done():
        raise HTTPException(409, "AMOEBA is already generating a response.")
    message = payload.message.strip()
    if not payload.resume_turn and not message:
        raise HTTPException(422, "Enter a question for AMOEBA.")
    if PRIVATE_TEXT.search(message):
        raise HTTPException(422, "Remove identifying details and private measurements before sending.")
    previous = conversation.turns[-1] if conversation and conversation.turns else None
    if payload.report_access is not None:
        raise HTTPException(400, "Private report sharing is disabled. Ask about the current report without sharing it externally.")
    report_access=None
    if payload.resume_turn and previous and previous["id"]==payload.resume_turn and previous.get("report_access")!=report_access:
        raise HTTPException(409,"Report-sharing permission changed. Ask a new question.")
    scope, context = await run_in_threadpool(workspace_context, key[0], payload.route, payload.analysis_id, report_access, payload.ui_stage)
    local_answer = None
    report_topics = ()
    if not payload.resume_turn and is_status_question(context, message):
        local_answer = status_answer(context)
    elif not payload.resume_turn and payload.route == "Analysis" and payload.analysis_id:
        prior_topics = ()
        if (previous and previous.get("local_only") and previous["scope"] == scope
                and previous.get("view_id") == payload.analysis_id
                and previous.get("context", {}).get("page") == "Analysis"):
            prior_topics = previous.get("report_topics", ())
        report_topics = report_question_topics(message, prior_topics)
        if report_topics:
            local_answer = await run_in_threadpool(local_report_answer, key[0], payload.analysis_id, report_topics)
    if local_answer is None and not provider:
        raise HTTPException(503,"AMOEBA is unavailable. The server AI provider needs configuration.")
    await run_in_threadpool(identity, request.headers.get("authorization"))
    # Recheck after awaiting the database read.
    conversation = CONVERSATIONS.get(key)
    if conversation and conversation.task and not conversation.task.done():
        raise HTTPException(409, "AMOEBA is already generating a response.")
    if conversation and sum(len(row["question"]) + len(row["answer"]) for row in conversation.turns) >= MAX_TRANSCRIPT:
        raise HTTPException(409, "This conversation has reached its session capacity.")
    existing = conversation.turns[-1] if conversation and conversation.turns else None
    if payload.resume_turn and (not existing or existing["id"] != payload.resume_turn
                                or existing["scope"] != scope or existing.get("view_id")!=payload.analysis_id
                                or existing.get("context")!=context or existing.get("report_access")!=report_access
                                or existing["status"] in {*ACTIVE, "complete"}):
        raise HTTPException(409, "Open the original workspace page to continue this response.")
    _limited(key[0])
    conversation = _conversation(key, expires_at)
    if payload.resume_turn:
        turn = existing
        turn["context"] = context
    else:
        turn = {"id": uuid4().hex, "question": message, "answer": "", "scope":scope, "context":context, "report_access":report_access, "view_id":payload.analysis_id}
        conversation.turns.append(turn)
    if local_answer is not None:
        turn.update(answer=local_answer, status="complete", notice="", local_only=True, report_topics=report_topics)
        conversation.notify()
    else:
        turn.update(status="thinking", notice="")
        conversation.task = asyncio.create_task(_generate(conversation, turn))
    return JSONResponse(_snapshot(conversation), status_code=202, headers=CACHE)


@router.post("/stop", status_code=204)
async def stop(session=Depends(identity)):
    conversation = CONVERSATIONS.get(session[0])
    if conversation and conversation.task and not conversation.task.done():
        conversation.turns[-1].update(status="stopped", notice="Generation stopped.")
        conversation.task.cancel()
        conversation.notify()


def _event(value):
    return "data: " + json.dumps(value, ensure_ascii=False) + "\n\n"


@router.get("/stream")
async def stream(request: Request, session=Depends(identity)):
    key, _ = session
    conversation = CONVERSATIONS.get(key)

    async def events():
        snapshot = _snapshot(conversation)
        latest = snapshot["turns"][-1] if snapshot["turns"] else None
        turn = conversation.turns[-1] if latest else None
        sent = len(latest["answer"]) if latest else 0
        previous = latest["status"] if latest else None
        yield _event({"type":"snapshot", **snapshot})
        while turn and previous in ACTIVE and CONVERSATIONS.get(key) is conversation:
            if previous == "responding" and turn["status"] == "responding" and len(turn["answer"]) > sent:
                # Batch provider tokens for the browser without delaying the first chunk.
                await asyncio.sleep(.032)
                if CONVERSATIONS.get(key) is not conversation:
                    return
            text = turn["answer"][sent:]
            status = turn["status"]
            if text or status != previous:
                sent += len(text)
                previous = status
                yield _event({"type":"delta", "id":turn["id"], "text":text, "status":status, "notice":turn["notice"]})
                continue
            try:
                await asyncio.wait_for(conversation.changed.wait(), timeout=10)
            except TimeoutError:
                yield ": ping\n\n"
            if await request.is_disconnected():
                return

    return StreamingResponse(events(), media_type="text/event-stream", headers=CACHE)
