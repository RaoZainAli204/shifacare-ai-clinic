"""Appointment service.

Every read and write of appointments goes through this module. The AI can only reach it
through tools, and every function here takes the logged-in user from the session, never
from text the AI produced.

Flow for any change:  propose_*()  ->  pending row in `proposals`  ->  patient presses
Confirm  ->  confirm_proposal() re-checks every rule inside a transaction and saves.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import psycopg
from psycopg import errors as pg_errors

from .clinic import (
    DOCTORS,
    Doctor,
    SlotProblem,
    check_slot_rules,
    day_slots,
    fmt_date_full,
    fmt_dt_full,
    fmt_dt_short,
    get_doctor,
)
from .config import clinic_now, clinic_today
from .models import CurrentUser

log = logging.getLogger(__name__)

ALTERNATIVE_SEARCH_DAYS = 21
MAX_UPCOMING_PER_PATIENT = 5  # stops one account from hoarding slots


@dataclass
class Outcome:
    """Result of a booking operation: a patient-facing message plus structured data."""

    ok: bool
    code: str
    message: str
    payload: dict | None = None
    changed: bool = False  # True when appointments in the database changed
    data: dict = field(default_factory=dict)  # extra facts for the AI

    def for_ai(self) -> dict:
        out = {"ok": self.ok, "code": self.code, "message_shown_to_patient": self.message}
        out.update(self.data)
        return out


# ----------------------------------------------------------------- reading

APPT_SELECT = """
    SELECT a.id, a.doctor_id, a.patient_id, a.start_at, a.status, a.reason,
           a.created_at, a.updated_at, u.full_name AS patient_name, u.email AS patient_email
    FROM appointments a
    JOIN users u ON u.id = a.patient_id
"""


def appointment_dict(row: dict, include_patient: bool = False) -> dict:
    doctor = get_doctor(row["doctor_id"])
    start: datetime = row["start_at"]
    out = {
        "id": row["id"],
        "doctor_id": doctor.id,
        "doctor_name": doctor.name,
        "doctor_short_name": doctor.short_name,
        "speciality": doctor.speciality,
        "start": start.isoformat(timespec="minutes"),
        "date": start.date().isoformat(),
        "time": f"{start:%H:%M}",
        "label": fmt_dt_full(start),
        "label_short": fmt_dt_short(start),
        "status": row["status"],
        "reason": row.get("reason"),
        "is_upcoming": row["status"] == "BOOKED" and start > clinic_now(),
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
    }
    if include_patient:
        out["patient_id"] = row["patient_id"]
        out["patient_name"] = row["patient_name"]
        out["patient_email"] = row["patient_email"]
    return out


def _history_text(entry: dict) -> str:
    who = {"patient": "patient", "reception": "reception", "doctor": "doctor"}.get(entry["by_role"], "system")
    old, new = entry["old_start"], entry["new_start"]
    if entry["action"] == "CREATED":
        if entry["by_role"] == "system":
            return f"Booked for {fmt_dt_short(new)} (seed data)"
        return f"Booked for {fmt_dt_short(new)} by {who}"
    if entry["action"] == "RESCHEDULED":
        return f"Rescheduled from {fmt_dt_short(old)} to {fmt_dt_short(new)} by {who}"
    return f"Cancelled by {who} (was {fmt_dt_short(old)})"


def history_for(conn: psycopg.Connection, appointment_ids: list[int]) -> dict[int, list[dict]]:
    if not appointment_ids:
        return {}
    rows = conn.execute(
        """
        SELECT c.id, c.appointment_id, c.action, c.old_start, c.new_start, c.by_role, c.note,
               c.created_at, u.full_name AS by_name
        FROM change_log c LEFT JOIN users u ON u.id = c.by_user_id
        WHERE c.appointment_id = ANY(%s)
        ORDER BY c.created_at, c.id
        """,
        (appointment_ids,),
    ).fetchall()
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(r["appointment_id"], []).append(_history_entry(r))
    return out


def _history_entry(r: dict) -> dict:
    return {
        "id": r["id"],
        "appointment_id": r["appointment_id"],
        "action": r["action"],
        "old_start": r["old_start"].isoformat(timespec="minutes") if r["old_start"] else None,
        "new_start": r["new_start"].isoformat(timespec="minutes") if r["new_start"] else None,
        "by_role": r["by_role"],
        "by_name": r.get("by_name"),
        "at": r["created_at"].isoformat(),
        "text": _history_text(r),
    }


def list_patient_appointments(conn: psycopg.Connection, patient_id: int) -> list[dict]:
    rows = conn.execute(
        APPT_SELECT + " WHERE a.patient_id = %s ORDER BY a.start_at", (patient_id,)
    ).fetchall()
    hist = history_for(conn, [r["id"] for r in rows])
    items = []
    for r in rows:
        item = appointment_dict(r)
        item["history"] = hist.get(r["id"], [])
        items.append(item)
    # upcoming booked first, then past/cancelled
    items.sort(key=lambda a: (not a["is_upcoming"], a["start"]))
    return items


def upcoming_booked(conn: psycopg.Connection, patient_id: int) -> list[dict]:
    rows = conn.execute(
        APPT_SELECT
        + " WHERE a.patient_id = %s AND a.status = 'BOOKED' AND a.start_at > %s ORDER BY a.start_at",
        (patient_id, clinic_now()),
    ).fetchall()
    return [appointment_dict(r) | {"_start": r["start_at"]} for r in rows]


def list_all_appointments(
    conn: psycopg.Connection,
    doctor_id: int | None = None,
    on_date: date | None = None,
    status: str | None = None,
) -> list[dict]:
    where, params = [], []
    if doctor_id:
        where.append("a.doctor_id = %s")
        params.append(doctor_id)
    if on_date:
        where.append("a.start_at >= %s AND a.start_at < %s")
        params += [datetime.combine(on_date, time.min), datetime.combine(on_date + timedelta(days=1), time.min)]
    if status:
        where.append("a.status = %s")
        params.append(status.upper())
    sql = APPT_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY a.start_at, a.doctor_id"
    rows = conn.execute(sql, params).fetchall()
    hist = history_for(conn, [r["id"] for r in rows])
    out = []
    for r in rows:
        item = appointment_dict(r, include_patient=True)
        item["history"] = hist.get(r["id"], [])
        out.append(item)
    return out


def recent_changes(conn: psycopg.Connection, limit: int = 50) -> list[dict]:
    rows = conn.execute(
        """
        SELECT c.id, c.appointment_id, c.action, c.old_start, c.new_start, c.by_role, c.note,
               c.created_at, u.full_name AS by_name, p.full_name AS patient_name, a.doctor_id
        FROM change_log c
        JOIN appointments a ON a.id = c.appointment_id
        JOIN users p ON p.id = a.patient_id
        LEFT JOIN users u ON u.id = c.by_user_id
        ORDER BY c.created_at DESC, c.id DESC
        LIMIT %s
        """,
        (limit,),
    ).fetchall()
    out = []
    for r in rows:
        e = _history_entry(r)
        e["patient_name"] = r["patient_name"]
        e["doctor_name"] = get_doctor(r["doctor_id"]).name
        out.append(e)
    return out


# ------------------------------------------------------------ availability

def booked_starts(conn: psycopg.Connection, doctor_id: int, start_day: date, end_day: date) -> set[datetime]:
    """Booked slot starts for a doctor in [start_day, end_day] (inclusive)."""
    rows = conn.execute(
        """SELECT start_at FROM appointments
           WHERE doctor_id = %s AND status = 'BOOKED' AND start_at >= %s AND start_at < %s""",
        (doctor_id, datetime.combine(start_day, time.min),
         datetime.combine(end_day + timedelta(days=1), time.min)),
    ).fetchall()
    return {r["start_at"] for r in rows}


def free_slots(conn: psycopg.Connection, doctor: Doctor, d: date) -> list[datetime]:
    booked = booked_starts(conn, doctor.id, d, d)
    return [s for s in day_slots(doctor, d) if s not in booked]


def find_alternatives(
    conn: psycopg.Connection,
    doctor: Doctor,
    requested_day: date,
    preferred: time | None,
    n: int = 4,
) -> list[datetime]:
    """Nearest real free slots: up to 3 on the requested day (closest to the requested time),
    then the following working days (2 per day, closest to the requested time)."""
    today = clinic_today()
    first_day = max(requested_day, today)
    last_day = first_day + timedelta(days=ALTERNATIVE_SEARCH_DAYS)
    booked = booked_starts(conn, doctor.id, first_day, last_day)
    pref_min = (preferred.hour * 60 + preferred.minute) if preferred else None

    def ranked(d: date) -> list[datetime]:
        slots = [s for s in day_slots(doctor, d) if s not in booked]
        if pref_min is None:
            return slots
        return sorted(slots, key=lambda s: (abs(s.hour * 60 + s.minute - pref_min), s))

    results: list[datetime] = []
    if requested_day >= today:
        results += ranked(requested_day)[:3]
    d = max(requested_day + timedelta(days=1), today)
    while len(results) < n and d <= last_day:
        results += ranked(d)[: min(2, n - len(results))]
        d += timedelta(days=1)
    return sorted(results)


def next_working_day(doctor: Doctor, after: date) -> date | None:
    d = max(after, clinic_today() - timedelta(days=1)) + timedelta(days=1)
    for _ in range(14):
        if day_slots(doctor, d):
            return d
        d += timedelta(days=1)
    return None


def day_availability(conn: psycopg.Connection, doctor: Doctor, d: date) -> dict:
    """What the AI (and UI) sees for one doctor on one day. Never includes patient names."""
    base = {"doctor": doctor.name, "speciality": doctor.speciality, "date": d.isoformat(),
            "date_label": fmt_date_full(d), "working_hours": f"{doctor.days_label}, {doctor.hours_label}"}
    probe = check_slot_rules(doctor, datetime.combine(d, doctor.slot_times()[-1]))
    if probe and probe[0] in (SlotProblem.PAST, SlotProblem.CLINIC_CLOSED, SlotProblem.DOCTOR_OFF, SlotProblem.TOO_FAR):
        alts = find_alternatives(conn, doctor, d, None)
        return base | {"open": False, "reason": probe[1], "free_slots": [],
                       "suggested_alternatives": [fmt_dt_full(a) for a in alts]}
    free = free_slots(conn, doctor, d)
    all_slots = day_slots(doctor, d)
    out = base | {"open": True, "free_slots": [f"{s:%H:%M}" for s in free],
                  "booked_slots": [f"{s:%H:%M}" for s in all_slots if s not in free]}
    if not free:
        out["reason"] = f"{doctor.name} is fully booked on {fmt_date_full(d)}."
        out["suggested_alternatives"] = [fmt_dt_full(a) for a in find_alternatives(conn, doctor, d, None)]
    return out


def schedule_grid(conn: psycopg.Connection, d: date, include_patients: bool) -> list[dict]:
    """Per-doctor slot grid for one day (reception sees patient names, patients do not)."""
    out = []
    for doctor in DOCTORS:
        rows = conn.execute(
            APPT_SELECT + " WHERE a.doctor_id = %s AND a.status = 'BOOKED' AND a.start_at >= %s AND a.start_at < %s",
            (doctor.id, datetime.combine(d, time.min), datetime.combine(d + timedelta(days=1), time.min)),
        ).fetchall()
        by_start = {r["start_at"]: r for r in rows}
        working = doctor.works_on(d) and d.weekday() < 5
        slots = []
        if working:
            for t in doctor.slot_times():
                dt = datetime.combine(d, t)
                r = by_start.get(dt)
                slot = {"time": f"{t:%H:%M}", "start": dt.isoformat(timespec="minutes"),
                        "status": "BOOKED" if r else ("PAST" if dt <= clinic_now() else "FREE")}
                if r and include_patients:
                    slot["appointment_id"] = r["id"]
                    slot["patient_name"] = r["patient_name"]
                slots.append(slot)
        out.append({"doctor": doctor.to_dict(), "working": working, "slots": slots})
    return out


def slot_option(doctor: Doctor, dt: datetime) -> dict:
    return {"doctor_id": doctor.id, "doctor_name": doctor.name,
            "start": dt.isoformat(timespec="minutes"), "label": fmt_dt_full(dt), "label_short": fmt_dt_short(dt)}


# ----------------------------------------------------------- proposals

def proposal_dict(row: dict) -> dict:
    doctor = get_doctor(row["doctor_id"])
    old, new = row.get("old_start"), row.get("new_start")
    return {
        "id": row["id"],
        "action": row["action"],
        "status": row["status"],
        "appointment_id": row.get("appointment_id"),
        "doctor_id": doctor.id,
        "doctor_name": doctor.name,
        "speciality": doctor.speciality,
        "old_start": old.isoformat(timespec="minutes") if old else None,
        "new_start": new.isoformat(timespec="minutes") if new else None,
        "old_label": fmt_dt_full(old) if old else None,
        "new_label": fmt_dt_full(new) if new else None,
        "reason": row.get("reason"),
    }


def get_pending_proposal(conn: psycopg.Connection, patient_id: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM proposals WHERE patient_id = %s AND status = 'PENDING' ORDER BY id DESC LIMIT 1",
        (patient_id,),
    ).fetchone()
    return proposal_dict(row) if row else None


def proposal_statuses(conn: psycopg.Connection, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = conn.execute("SELECT id, status FROM proposals WHERE id = ANY(%s)", (ids,)).fetchall()
    return {r["id"]: r["status"] for r in rows}


def _create_proposal(conn, user: CurrentUser, action: str, doctor: Doctor, appointment_id: int | None,
                     old_start: datetime | None, new_start: datetime | None, reason: str | None) -> dict:
    with conn.transaction():
        conn.execute(
            "UPDATE proposals SET status = 'SUPERSEDED', resolved_at = now() WHERE patient_id = %s AND status = 'PENDING'",
            (user.id,),
        )
        row = conn.execute(
            """INSERT INTO proposals (patient_id, action, appointment_id, doctor_id, old_start, new_start, reason)
               VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING *""",
            (user.id, action, appointment_id, doctor.id, old_start, new_start, reason),
        ).fetchone()
    return proposal_dict(row)


def _slot_taken(conn, doctor: Doctor, start: datetime) -> bool:
    return conn.execute(
        "SELECT 1 FROM appointments WHERE doctor_id = %s AND start_at = %s AND status = 'BOOKED'",
        (doctor.id, start),
    ).fetchone() is not None


def _patient_clash(conn, patient_id: int, start: datetime, ignore_id: int | None = None) -> dict | None:
    row = conn.execute(
        APPT_SELECT + " WHERE a.patient_id = %s AND a.start_at = %s AND a.status = 'BOOKED' AND a.id <> %s",
        (patient_id, start, ignore_id or 0),
    ).fetchone()
    return appointment_dict(row) if row else None


def _unavailable(conn, code: str, reason: str, doctor: Doctor, requested: datetime, action: str,
                 appointment_id: int | None = None) -> Outcome:
    alts = find_alternatives(conn, doctor, requested.date(), requested.time())
    parts = [reason]
    if code == SlotProblem.CLINIC_CLOSED or code == SlotProblem.DOCTOR_OFF:
        nxt = next_working_day(doctor, requested.date())
        if nxt:
            parts.append(f"The next day {doctor.short_name} is available is {fmt_date_full(nxt)}.")
    if alts:
        parts.append("Here are the nearest free slots with " + doctor.name + ":")
        parts.append("\n".join(f"- {fmt_dt_full(a)}" for a in alts))
        parts.append("Would you like one of these? Just tell me which one (or tap it).")
    else:
        parts.append(f"I couldn't find any free slot with {doctor.name} in the next three weeks.")
    message = " ".join(parts[:2]) + ("\n" + "\n".join(parts[2:]) if len(parts) > 2 else "")
    payload = {
        "kind": "unavailable",
        "code": code,
        "action": action,
        "appointment_id": appointment_id,
        "doctor_id": doctor.id,
        "requested_start": requested.isoformat(timespec="minutes"),
        "alternatives": [slot_option(doctor, a) for a in alts],
    }
    return Outcome(False, code, message, payload,
                   data={"reason": reason, "nearest_free_slots": [fmt_dt_full(a) for a in alts],
                         "nothing_was_booked_or_changed": True})


def propose_booking(conn, user: CurrentUser, doctor: Doctor, start: datetime, reason: str | None = None) -> Outcome:
    problem = check_slot_rules(doctor, start)
    if problem:
        return _unavailable(conn, problem[0], problem[1], doctor, start, "BOOK")
    if _slot_taken(conn, doctor, start):
        return _unavailable(conn, SlotProblem.TAKEN,
                            f"Sorry, {fmt_dt_full(start)} with {doctor.name} is already booked, so I can't book that slot.",
                            doctor, start, "BOOK")
    clash = _patient_clash(conn, user.id, start)
    if clash:
        return _unavailable(conn, SlotProblem.PATIENT_BUSY,
                            f"You already have an appointment with {clash['doctor_name']} on {clash['label']}.",
                            doctor, start, "BOOK")
    if len(upcoming_booked(conn, user.id)) >= MAX_UPCOMING_PER_PATIENT:
        return Outcome(False, "TOO_MANY",
                       f"You already have {MAX_UPCOMING_PER_PATIENT} upcoming appointments, which is the limit. "
                       "Please cancel or move one first, or call reception.")
    proposal = _create_proposal(conn, user, "BOOK", doctor, None, None, start, reason)
    message = (f"Good news: {start:%H:%M} on {fmt_date_full(start.date())} is free with {doctor.name} "
               f"({doctor.speciality_short}).\nShall I book it for you? Please confirm.")
    return Outcome(True, "PROPOSED", message, {"kind": "proposal", "proposal": proposal},
                   data={"proposal": proposal, "waiting_for_patient_confirmation": True})


def propose_reschedule(conn, user: CurrentUser, appt: dict, new_start: datetime) -> Outcome:
    doctor = get_doctor(appt["doctor_id"])
    old_start: datetime = appt["_start"]
    if new_start == old_start:
        return Outcome(False, SlotProblem.SAME_SLOT,
                       f"Your appointment with {doctor.name} is already on {fmt_dt_full(old_start)}, so there is nothing to change.")
    problem = check_slot_rules(doctor, new_start)
    if problem:
        return _unavailable(conn, problem[0], problem[1], doctor, new_start, "RESCHEDULE", appt["id"])
    if _slot_taken(conn, doctor, new_start):
        return _unavailable(conn, SlotProblem.TAKEN,
                            f"Sorry, {fmt_dt_full(new_start)} with {doctor.name} is already booked, so I can't move your appointment there.",
                            doctor, new_start, "RESCHEDULE", appt["id"])
    clash = _patient_clash(conn, user.id, new_start, ignore_id=appt["id"])
    if clash:
        return _unavailable(conn, SlotProblem.PATIENT_BUSY,
                            f"You already have another appointment with {clash['doctor_name']} on {clash['label']}.",
                            doctor, new_start, "RESCHEDULE", appt["id"])
    proposal = _create_proposal(conn, user, "RESCHEDULE", doctor, appt["id"], old_start, new_start, appt.get("reason"))
    message = (f"{new_start:%H:%M} on {fmt_date_full(new_start.date())} is free with {doctor.name}.\n"
               f"Move your appointment from {fmt_dt_full(old_start)} to {fmt_dt_full(new_start)}? Please confirm.")
    return Outcome(True, "PROPOSED", message, {"kind": "proposal", "proposal": proposal},
                   data={"proposal": proposal, "waiting_for_patient_confirmation": True})


def propose_cancellation(conn, user: CurrentUser, appt: dict) -> Outcome:
    doctor = get_doctor(appt["doctor_id"])
    start: datetime = appt["_start"]
    proposal = _create_proposal(conn, user, "CANCEL", doctor, appt["id"], start, None, appt.get("reason"))
    message = f"Cancel your appointment with {doctor.name} on {fmt_dt_full(start)}? Please confirm."
    return Outcome(True, "PROPOSED", message, {"kind": "proposal", "proposal": proposal},
                   data={"proposal": proposal, "waiting_for_patient_confirmation": True})


def pick_patient_appointment(conn, user: CurrentUser, appointment_id=None, doctor: Doctor | None = None,
                             on_date: date | None = None) -> tuple[dict | None, str | None]:
    """Find which of the patient's own upcoming appointments a request refers to."""
    appts = upcoming_booked(conn, user.id)
    if not appts:
        return None, "You don't have any upcoming appointments to change. Would you like to book a new one?"
    if appointment_id not in (None, ""):
        try:
            match = [a for a in appts if a["id"] == int(appointment_id)]
        except (TypeError, ValueError):
            match = []
        if match:
            return match[0], None
    candidates = appts
    if doctor:
        narrowed = [a for a in candidates if a["doctor_id"] == doctor.id]
        candidates = narrowed or candidates
    if on_date:
        narrowed = [a for a in candidates if a["date"] == on_date.isoformat()]
        candidates = narrowed or candidates
    if len(candidates) == 1:
        return candidates[0], None
    listing = "\n".join(f"- {a['doctor_name']} on {a['label']}" for a in candidates)
    return None, f"You have more than one upcoming appointment:\n{listing}\nWhich one do you mean?"


# ------------------------------------------------------ confirm / discard

def _log_change(conn, appointment_id: int, action: str, old: datetime | None, new: datetime | None,
                user: CurrentUser, note: str | None = None) -> None:
    conn.execute(
        """INSERT INTO change_log (appointment_id, action, old_start, new_start, by_user_id, by_role, note)
           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
        (appointment_id, action, old, new, user.id, user.role, note),
    )


def confirm_proposal(conn: psycopg.Connection, user: CurrentUser, proposal_id: int) -> Outcome:
    """Run a pending proposal. Re-checks every rule; the unique index is the final guard."""
    try:
        with conn.transaction():
            row = conn.execute(
                "SELECT * FROM proposals WHERE id = %s AND patient_id = %s FOR UPDATE",
                (proposal_id, user.id),
            ).fetchone()
            if not row:
                return Outcome(False, "NOT_FOUND", "I couldn't find that request. Nothing was changed.")
            if row["status"] != "PENDING":
                msg = {
                    "CONFIRMED": "That change was already confirmed.",
                    "DISCARDED": "That request was cancelled, so nothing was changed.",
                    "SUPERSEDED": "That request was replaced by a newer one, so nothing was changed.",
                    "FAILED": "That request could not be completed, so nothing was changed.",
                }.get(row["status"], "That request is no longer active.")
                return Outcome(False, "NOT_PENDING", msg, data={"status": row["status"]})

            doctor = get_doctor(row["doctor_id"])
            action, new_start, old_start = row["action"], row["new_start"], row["old_start"]

            def fail(code: str, reason: str) -> Outcome:
                conn.execute("UPDATE proposals SET status = 'FAILED', resolved_at = now() WHERE id = %s", (proposal_id,))
                if new_start:
                    out = _unavailable(conn, code, reason + " Nothing was changed.", doctor, new_start,
                                       "BOOK" if action == "BOOK" else "RESCHEDULE", row["appointment_id"])
                    return out
                return Outcome(False, code, reason + " Nothing was changed.")

            if action in ("BOOK", "RESCHEDULE"):
                problem = check_slot_rules(doctor, new_start)
                if problem:
                    return fail(problem[0], problem[1])

            if action == "BOOK":
                clash = _patient_clash(conn, user.id, new_start)
                if clash:
                    return fail(SlotProblem.PATIENT_BUSY,
                                f"You already have an appointment with {clash['doctor_name']} on {clash['label']}.")
                appt = conn.execute(
                    """INSERT INTO appointments (doctor_id, patient_id, start_at, status, reason)
                       VALUES (%s, %s, %s, 'BOOKED', %s) RETURNING id""",
                    (doctor.id, user.id, new_start, row["reason"]),
                ).fetchone()
                appointment_id = appt["id"]
                _log_change(conn, appointment_id, "CREATED", None, new_start, user, "Booked via assistant")
                message = (f"Done! Your appointment with {doctor.name} ({doctor.speciality_short}) is booked for "
                           f"{fmt_dt_full(new_start)}.")
            else:
                appt = conn.execute(
                    "SELECT * FROM appointments WHERE id = %s AND patient_id = %s FOR UPDATE",
                    (row["appointment_id"], user.id),
                ).fetchone()
                if not appt or appt["status"] != "BOOKED" or appt["start_at"] != old_start:
                    return fail("APPOINTMENT_CHANGED",
                                "Your appointment has changed since I suggested this, so I didn't apply it.")
                appointment_id = appt["id"]
                if action == "RESCHEDULE":
                    clash = _patient_clash(conn, user.id, new_start, ignore_id=appointment_id)
                    if clash:
                        return fail(SlotProblem.PATIENT_BUSY,
                                    f"You already have another appointment with {clash['doctor_name']} on {clash['label']}.")
                    conn.execute(
                        "UPDATE appointments SET start_at = %s, updated_at = now() WHERE id = %s",
                        (new_start, appointment_id),
                    )
                    _log_change(conn, appointment_id, "RESCHEDULED", old_start, new_start, user, "Rescheduled via assistant")
                    message = (f"Done! Your appointment with {doctor.name} has been moved from "
                               f"{fmt_dt_full(old_start)} to {fmt_dt_full(new_start)}.")
                else:
                    conn.execute(
                        "UPDATE appointments SET status = 'CANCELLED', updated_at = now() WHERE id = %s",
                        (appointment_id,),
                    )
                    _log_change(conn, appointment_id, "CANCELLED", old_start, None, user, "Cancelled via assistant")
                    message = f"Done. Your appointment with {doctor.name} on {fmt_dt_full(old_start)} has been cancelled."

            conn.execute(
                "UPDATE proposals SET status = 'CONFIRMED', resolved_at = now(), appointment_id = %s WHERE id = %s",
                (appointment_id, proposal_id),
            )
            final = conn.execute(APPT_SELECT + " WHERE a.id = %s", (appointment_id,)).fetchone()
            appointment = appointment_dict(final)
            return Outcome(True, "CONFIRMED", message,
                           {"kind": "result", "action": action, "appointment": appointment, "proposal_id": proposal_id},
                           changed=True, data={"appointment": appointment})
    except pg_errors.UniqueViolation:
        # Someone else grabbed the slot between proposal and confirm. Whole transaction rolled back.
        log.info("Slot taken at confirm time (proposal %s)", proposal_id)
        row = conn.execute("SELECT * FROM proposals WHERE id = %s", (proposal_id,)).fetchone()
        conn.execute("UPDATE proposals SET status = 'FAILED', resolved_at = now() WHERE id = %s", (proposal_id,))
        doctor = get_doctor(row["doctor_id"])
        return _unavailable(
            conn, SlotProblem.TAKEN,
            f"Sorry, {fmt_dt_full(row['new_start'])} with {doctor.name} was just booked by someone else. Nothing was changed.",
            doctor, row["new_start"], "BOOK" if row["action"] == "BOOK" else "RESCHEDULE", row["appointment_id"],
        )


def discard_proposal(conn: psycopg.Connection, user: CurrentUser, proposal_id: int) -> Outcome:
    with conn.transaction():
        row = conn.execute(
            "SELECT * FROM proposals WHERE id = %s AND patient_id = %s FOR UPDATE", (proposal_id, user.id)
        ).fetchone()
        if not row:
            return Outcome(False, "NOT_FOUND", "I couldn't find that request. Nothing was changed.")
        if row["status"] != "PENDING":
            return Outcome(False, "NOT_PENDING", "That request is no longer active. Nothing was changed.")
        conn.execute("UPDATE proposals SET status = 'DISCARDED', resolved_at = now() WHERE id = %s", (proposal_id,))
    if row["action"] == "BOOK":
        message = "Okay, I haven't booked anything."
    else:
        message = "Okay, I've left your appointment exactly as it was. Nothing was changed."
    return Outcome(True, "DISCARDED", message + " Is there anything else I can help with?",
                   {"kind": "discarded", "proposal_id": proposal_id})


def reception_cancel(conn: psycopg.Connection, user: CurrentUser, appointment_id: int) -> Outcome:
    with conn.transaction():
        appt = conn.execute("SELECT * FROM appointments WHERE id = %s FOR UPDATE", (appointment_id,)).fetchone()
        if not appt or appt["status"] != "BOOKED":
            return Outcome(False, "NOT_FOUND", "Appointment not found or already cancelled.")
        conn.execute("UPDATE appointments SET status = 'CANCELLED', updated_at = now() WHERE id = %s", (appointment_id,))
        conn.execute(
            "UPDATE proposals SET status = 'SUPERSEDED', resolved_at = now() WHERE appointment_id = %s AND status = 'PENDING'",
            (appointment_id,),
        )
        _log_change(conn, appointment_id, "CANCELLED", appt["start_at"], None, user, "Cancelled by reception")
    return Outcome(True, "CANCELLED", "Appointment cancelled.", changed=True)
