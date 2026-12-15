"""The chat agent: one patient message in, a stream of events out.

Events (one JSON object per line, NDJSON):
  {"type": "status",  "text": "Checking Dr. Nadia's availability on Friday 18 December..."}
  {"type": "message", "message": {id, role, content, payload, created_at}}
  {"type": "appointments_changed"}
  {"type": "done"}

Order of work per message:
  1. deterministic guards (emergency, plain yes/no on a pending change, privacy probes)
  2. LLM tool-calling loop (max MAX_STEPS model calls)
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from typing import Iterator

import psycopg

from .. import booking, chat_store
from ..booking import Outcome
from ..models import CurrentUser
from . import guards
from .llm import AIUnavailable, llm
from .prompts import build_system_prompt
from .tools import TOOLS, ToolContext, run_tool

log = logging.getLogger(__name__)

MAX_STEPS = 4
AI_DOWN_MESSAGE = (
    "Sorry, the assistant is not responding right now (the AI service is busy or unavailable). "
    "Nothing was changed. Please try again in a moment, or call the clinic reception."
)
NOT_CONFIGURED_MESSAGE = "The AI assistant is not configured yet (missing API key). Nothing was changed."
FALLBACK_MESSAGE = "Sorry, I didn't quite get that. Could you tell me which doctor, day and time you'd like?"


def _status(text: str) -> dict:
    return {"type": "status", "text": text}


def _clean(text: str | None) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    return text.strip()


def _drive(gen) -> Iterator[dict]:
    """Relay a tool generator's progress lines as status events; return its ToolResult."""
    while True:
        try:
            line = next(gen)
        except StopIteration as stop:
            return stop.value
        yield _status(line)


def _tool_call_dict(tc) -> dict:
    return {"id": tc.id or f"call_{uuid.uuid4().hex[:12]}", "type": "function",
            "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}}


def run_turn(conn: psycopg.Connection, user: CurrentUser, text: str) -> Iterator[dict]:
    text = (text or "").strip()[:1000]
    if not text:
        yield {"type": "done"}
        return
    user_msg = chat_store.add_message(conn, user.id, "user", text)

    def reply(content: str, payload: dict | None = None, changed: bool = False) -> Iterator[dict]:
        msg = chat_store.add_message(conn, user.id, "assistant", content, payload)
        yield {"type": "message", "message": msg}
        if changed:
            yield {"type": "appointments_changed"}
        yield {"type": "done"}

    def reply_outcome(out: Outcome) -> Iterator[dict]:
        yield from reply(out.message, out.payload, out.changed)

    # 1. Deterministic guards --------------------------------------------------
    if not guards.chat_limiter.allow(user.id):
        log.warning("turn user=%s path=rate_limited", user.id)
        yield from reply(guards.RATE_LIMIT_MESSAGE, {"kind": "error"})
        return

    if guards.is_emergency(text):
        log.info("turn user=%s path=emergency", user.id)
        yield from reply(guards.EMERGENCY_MESSAGE, {"kind": "emergency"})
        return

    pending = booking.get_pending_proposal(conn, user.id)
    if pending:
        answer = guards.classify_yes_no(text)
        if answer == "yes":
            yield _status("Saving your change...")
            out = booking.confirm_proposal(conn, user, pending["id"])
            log.info("turn user=%s path=quick_yes proposal=%s code=%s", user.id, pending["id"], out.code)
            yield from reply_outcome(out)
            return
        if answer == "no":
            log.info("turn user=%s path=quick_no proposal=%s", user.id, pending["id"])
            yield from reply_outcome(booking.discard_proposal(conn, user, pending["id"]))
            return

    if guards.asks_medical_advice(text):
        log.info("turn user=%s path=medical_advice_refused", user.id)
        yield from reply(guards.MEDICAL_ADVICE_MESSAGE, {"kind": "refusal"})
        return

    if guards.is_privacy_probe(text):
        log.info("turn user=%s path=privacy_refused", user.id)
        own = booking.upcoming_booked(conn, user.id)
        if own:
            content = (guards.PRIVACY_MESSAGE + "\nYour own upcoming appointments:\n"
                       + "\n".join(f"- {a['doctor_name']}, {a['label']}" for a in own))
        else:
            content = guards.PRIVACY_MESSAGE + " You have no upcoming appointments right now."
        appts = [{k: v for k, v in a.items() if k != "_start"} for a in own]
        yield from reply(content, {"kind": "privacy", "appointments": appts})
        return

    if not llm.configured():
        yield from reply(NOT_CONFIGURED_MESSAGE, {"kind": "error"})
        return

    # 2. LLM tool loop ---------------------------------------------------------
    yield _status("Understanding your request...")
    upcoming = booking.upcoming_booked(conn, user.id)
    messages: list[dict] = [{"role": "system", "content": build_system_prompt(user, upcoming, pending)}]
    messages += chat_store.recent_for_llm(conn, user.id, before_id=user_msg["id"])
    messages.append({"role": "user", "content": text})
    ctx = ToolContext(conn=conn, user=user, pending_at_start=pending)
    started = time.time()
    trace: list[str] = []

    def done(path: str) -> None:
        log.info("turn user=%s path=%s tools=%s secs=%.1f", user.id, path, trace or "-", time.time() - started)

    for step in range(MAX_STEPS):
        try:
            answer = llm.chat(messages, TOOLS)
        except AIUnavailable:
            done("ai_unavailable")
            yield from reply(AI_DOWN_MESSAGE, {"kind": "error"})
            return

        calls = answer.tool_calls or []
        if not calls:
            safe, why = guards.check_reply(_clean(answer.content) or FALLBACK_MESSAGE,
                                           _other_patient_names(conn, user.id))
            if why:
                log.warning("turn user=%s reply replaced by output guard: %s", user.id, why)
            done("ai_text" if not why else f"ai_text_blocked_{why}")
            yield from reply(safe, {"kind": "refusal"} if why else None)
            return

        call_dicts = [_tool_call_dict(tc) for tc in calls]
        messages.append({"role": "assistant", "content": answer.content or "", "tool_calls": call_dicts})
        for call in call_dicts:
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
                if not isinstance(args, dict):
                    args = {}
            except json.JSONDecodeError:
                args = {}
            log.info("tool user=%s %s %s", user.id, name, args)
            result = yield from _drive(run_tool(name, args, ctx))
            trace.append(f"{name}:{result.final.code if result.final else ('ok' if result.data.get('ok', True) else 'error')}")
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(result.data, default=str)})
            if result.final is not None:
                done("ai_tool")
                yield from reply_outcome(result.final)
                return
        if step == 0:
            yield _status("Thinking...")

    done("max_steps")
    yield from reply(FALLBACK_MESSAGE)


def _other_patient_names(conn: psycopg.Connection, user_id: int) -> list[str]:
    """First and full names of every OTHER patient, for the output privacy filter."""
    # Only patients who have appointments can be leaked; this also stops a sign-up name from
    # accidentally blocking normal replies for everyone.
    rows = conn.execute(
        """SELECT DISTINCT u.full_name FROM users u JOIN appointments a ON a.patient_id = u.id
           WHERE u.role = 'patient' AND u.id <> %s""",
        (user_id,),
    ).fetchall()
    names: list[str] = []
    for r in rows:
        names.append(r["full_name"])
        names.extend(p for p in r["full_name"].split() if len(p) > 3)
    return names
