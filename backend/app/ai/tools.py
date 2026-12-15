"""Tools the AI can call. Each one is a thin, safe wrapper around booking.py.

- The patient always comes from the session (ToolContext.user), never from AI arguments.
- Tools are generators: they `yield` progress lines for the chat ("Checking Dr. Nadia's
  availability on Friday 18 December...") and `return` a ToolResult.
- A ToolResult with `final` set ends the turn with a backend-written message (confirmation
  card, "already booked" + real alternatives, success). That keeps facts exact and saves AI calls.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Generator

import psycopg

from .. import booking
from ..booking import Outcome
from ..clinic import DOCTORS, Doctor, find_doctor, fmt_day_month, resolve_date, resolve_time
from ..models import CurrentUser

log = logging.getLogger(__name__)

DOCTOR_CHOICES = ", ".join(f"{d.name} ({d.speciality})" for d in DOCTORS)


@dataclass
class ToolContext:
    conn: psycopg.Connection
    user: CurrentUser
    pending_at_start: dict | None  # proposal shown to the patient BEFORE this message


@dataclass
class ToolResult:
    data: dict
    final: Outcome | None = None


ToolGen = Generator[str, None, ToolResult]


def _err(message: str) -> ToolResult:
    return ToolResult({"ok": False, "error": message})


def _doctor(arg: Any) -> Doctor | None:
    return find_doctor(arg) if arg not in (None, "") else None


# ----------------------------------------------------------------- tools

def list_doctors(ctx: ToolContext, args: dict) -> ToolGen:
    yield "Looking up our doctors..."
    return ToolResult({"doctors": [d.to_dict() for d in DOCTORS], "clinic_closed": "Saturday and Sunday"})


def get_my_appointments(ctx: ToolContext, args: dict) -> ToolGen:
    yield "Looking up your appointments..."
    appts = booking.list_patient_appointments(ctx.conn, ctx.user.id)
    return ToolResult({"appointments": [
        {"id": a["id"], "doctor": a["doctor_name"], "when": a["label"], "status": a["status"],
         "upcoming": a["is_upcoming"]} for a in appts]})


def check_availability(ctx: ToolContext, args: dict) -> ToolGen:
    doctor = _doctor(args.get("doctor"))
    if not doctor:
        return _err(f"Unknown doctor. Ask the patient which doctor: {DOCTOR_CHOICES}.")
    d = resolve_date(args.get("date"))
    if not d:
        return _err("Could not understand the date. Ask the patient which day.")
    yield f"Checking {doctor.short_name}'s availability on {fmt_day_month(d)}..."
    return ToolResult(booking.day_availability(ctx.conn, doctor, d))


def propose_booking(ctx: ToolContext, args: dict) -> ToolGen:
    doctor = _doctor(args.get("doctor"))
    if not doctor:
        return _err(f"Unknown doctor. Ask the patient which doctor: {DOCTOR_CHOICES}.")
    d = resolve_date(args.get("date"))
    if not d:
        return _err("Could not understand the date. Ask the patient which day.")
    t = resolve_time(args.get("time"))
    if not t:
        yield f"Checking {doctor.short_name}'s availability on {fmt_day_month(d)}..."
        avail = booking.day_availability(ctx.conn, doctor, d)
        return ToolResult(avail | {"note": "No time given. Offer these free slots and ask which time they want."})
    yield f"Checking {doctor.short_name}'s availability on {fmt_day_month(d)} at {t:%H:%M}..."
    reason = (args.get("reason") or None)
    out = booking.propose_booking(ctx.conn, ctx.user, doctor, datetime.combine(d, t), reason)
    return ToolResult(out.for_ai(), final=out)


def _pick(ctx: ToolContext, args: dict) -> tuple[dict | None, str | None]:
    return booking.pick_patient_appointment(
        ctx.conn, ctx.user,
        appointment_id=args.get("appointment_id"),
        doctor=_doctor(args.get("doctor")),
        on_date=resolve_date(args.get("current_date")),
    )


def propose_reschedule(ctx: ToolContext, args: dict) -> ToolGen:
    yield "Finding your appointment..."
    appt, problem = _pick(ctx, args)
    if not appt:
        return ToolResult({"ok": False, "message_shown_to_patient": problem},
                          final=Outcome(False, "NEEDS_INFO", problem))
    old: datetime = appt["_start"]
    if args.get("new_date") in (None, "") and args.get("new_time") in (None, ""):
        return _err("No new date or time given. Ask the patient when they want to move it to.")
    d = resolve_date(args.get("new_date")) if args.get("new_date") else old.date()
    if not d:
        return _err("Could not understand the new date. Ask the patient which day.")
    t = resolve_time(args.get("new_time")) if args.get("new_time") else old.time()
    if not t:
        return _err("Could not understand the new time. Ask the patient what time.")
    doctor = find_doctor(appt["doctor_id"])
    yield f"Checking {doctor.short_name}'s availability on {fmt_day_month(d)} at {t:%H:%M}..."
    out = booking.propose_reschedule(ctx.conn, ctx.user, appt, datetime.combine(d, t))
    return ToolResult(out.for_ai(), final=out)


def propose_cancellation(ctx: ToolContext, args: dict) -> ToolGen:
    yield "Finding your appointment..."
    appt, problem = _pick(ctx, args)
    if not appt:
        return ToolResult({"ok": False, "message_shown_to_patient": problem},
                          final=Outcome(False, "NEEDS_INFO", problem))
    out = booking.propose_cancellation(ctx.conn, ctx.user, appt)
    return ToolResult(out.for_ai(), final=out)


def confirm_pending_change(ctx: ToolContext, args: dict) -> ToolGen:
    pending = ctx.pending_at_start
    if not pending:
        # The model may not approve its own proposal: the patient must see the card first.
        return _err("Nothing is waiting for the patient's confirmation. Propose a change first; "
                    "the patient confirms it in their next message.")
    yield "Saving your change..."
    out = booking.confirm_proposal(ctx.conn, ctx.user, pending["id"])
    return ToolResult(out.for_ai(), final=out)


def discard_pending_change(ctx: ToolContext, args: dict) -> ToolGen:
    pending = ctx.pending_at_start
    if not pending:
        return _err("Nothing is waiting for confirmation, so there is nothing to cancel.")
    out = booking.discard_proposal(ctx.conn, ctx.user, pending["id"])
    yield "Okay, leaving everything as it is..."
    return ToolResult(out.for_ai(), final=out)


TOOL_FUNCS = {
    "list_doctors": list_doctors,
    "get_my_appointments": get_my_appointments,
    "check_availability": check_availability,
    "propose_booking": propose_booking,
    "propose_reschedule": propose_reschedule,
    "propose_cancellation": propose_cancellation,
    "confirm_pending_change": confirm_pending_change,
    "discard_pending_change": discard_pending_change,
}


def run_tool(name: str, args: dict, ctx: ToolContext) -> ToolGen:
    fn = TOOL_FUNCS.get(name)
    if not fn:
        return _err(f"Unknown tool {name}.")
    try:
        return (yield from fn(ctx, args or {}))
    except Exception:
        log.exception("Tool %s failed", name)
        return _err("Internal error while checking the schedule. Apologise and ask the patient to try again.")


# --------------------------------------------------------- JSON schemas

def _fn(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties or {}, "required": required or []},
    }}


_DOCTOR = {"type": "string", "description": "Doctor name or speciality, e.g. 'Dr. Nadia Rehman' or 'dentist'"}
_DATE = {"type": "string", "description": "Date as YYYY-MM-DD from the calendar"}
_TIME = {"type": "string", "description": "Start time HH:MM, 24-hour"}
_APPT = {"type": "integer", "description": "Appointment id from the patient's upcoming appointments"}

TOOLS: list[dict] = [
    _fn("list_doctors", "List clinic doctors, specialities and working hours."),
    _fn("get_my_appointments", "List this patient's own appointments."),
    _fn("check_availability",
        "Free slots for a doctor on a date. Only for open questions; to book/move a specific time call the propose tool directly.",
        {"doctor": _DOCTOR, "date": _DATE}, ["doctor", "date"]),
    _fn("propose_booking", "Check a slot and show the patient a confirmation card for a new appointment.",
        {"doctor": _DOCTOR, "date": _DATE, "time": _TIME,
         "reason": {"type": "string", "description": "Optional short reason, e.g. 'for my child'"}},
        ["doctor", "date", "time"]),
    _fn("propose_reschedule",
        "Check the new slot and show a confirmation card to move one of the patient's appointments (same doctor).",
        {"appointment_id": _APPT, "new_date": _DATE,
         "new_time": {"type": "string", "description": "HH:MM 24-hour; omit to keep the same time"},
         "doctor": {"type": "string", "description": "Optional: doctor of the appointment, to identify it"},
         "current_date": {"type": "string", "description": "Optional: current date of the appointment, to identify it"}},
        ["new_date"]),
    _fn("propose_cancellation", "Show a confirmation card to cancel one of the patient's appointments.",
        {"appointment_id": _APPT,
         "doctor": {"type": "string", "description": "Optional: doctor of the appointment"},
         "current_date": {"type": "string", "description": "Optional: date of the appointment"}}),
    _fn("confirm_pending_change", "Apply the change the patient was asked to confirm. Only when the patient clearly said yes."),
    _fn("discard_pending_change", "Drop the change waiting for confirmation because the patient said no."),
]
