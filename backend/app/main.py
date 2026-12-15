"""ShifaCare API (FastAPI).

Core REST API: auth, patient appointments, structured proposals + confirm,
reception (all appointments, history, reset) and doctor views.
The AI chat endpoint is added on top of the same booking service.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, Field

from . import booking, chat_store
from .ai.agent import run_turn
from .ai.llm import candidates
from .clinic import DOCTORS, fmt_date_full, fmt_date_short, fmt_dt_full, get_doctor
from .config import clinic_now, clinic_today, settings
from .db import close_pool, ensure_db_ready, get_conn
from .deps import current_user, db, doctor_only, patient_only, reception_only
from .models import CurrentUser
from .auth import router as auth_router
from .seed import reset_demo_data

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("shifacare")


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        ensure_db_ready()
    except Exception:  # keep the process up so /api/health can report the problem
        log.exception("Database initialisation failed")
    yield
    close_pool()


app = FastAPI(title="ShifaCare AI Clinic API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)

if settings.jwt_secret == "dev-only-secret-change-me":
    log.critical("JWT_SECRET is not set: using an insecure development secret!")


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
       "frame-ancestors 'none'")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    else:
        # Web app: always revalidate so a redeploy is picked up immediately (ETag keeps it cheap).
        response.headers.setdefault("Cache-Control", "no-cache")
        response.headers.setdefault("Content-Security-Policy", CSP)
    return response


# One error shape for the frontend: {"detail": "<message to show>", "fields": {field: message}}
@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    detail, fields = exc.detail, None
    if isinstance(detail, dict):
        detail, fields = detail.get("message", "Request failed."), detail.get("fields")
    body = {"detail": detail} | ({"fields": fields} if fields else {})
    return JSONResponse(body, status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    fields = {}
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", []) if x not in ("body", "query", "path")]
        fields[".".join(loc) or "request"] = err.get("msg", "Invalid value")
    return JSONResponse({"detail": "Please check the highlighted fields.", "fields": fields}, status_code=422)


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "Something went wrong on our side. Please try again."}, status_code=500)


# ------------------------------------------------------------------ public

@app.get("/api/health")
def health(conn: psycopg.Connection = Depends(db)):
    conn.execute("SELECT 1")
    return {"ok": True, "ai_configured": bool(candidates()), "ai_keys": len({c.api_key for c in candidates()})}


@app.get("/api/config")
def clinic_config():
    today = clinic_today()
    return {
        "clinic_name": "ShifaCare Family Clinic",
        "city": "Islamabad",
        "clinic_today": today.isoformat(),
        "clinic_now": clinic_now().isoformat(timespec="minutes"),
        "clinic_date_label": f"Clinic date: {fmt_date_short(today)}",
        "clinic_date_full": fmt_date_full(today),
        "timezone": settings.clinic_timezone,
        "slot_minutes": 30,
        "doctors": [d.to_dict() for d in DOCTORS],
    }


# ----------------------------------------------------------------- shared

def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, "Date must be YYYY-MM-DD.")


@app.get("/api/schedule")
def schedule(
    date_: str = Query(None, alias="date"),
    user: CurrentUser = Depends(current_user),
    conn: psycopg.Connection = Depends(db),
):
    """Slot grid for one day. Only reception sees patient names."""
    d = _parse_date(date_) or clinic_today()
    return {"date": d.isoformat(), "date_label": fmt_date_full(d),
            "doctors": booking.schedule_grid(conn, d, include_patients=user.role == "reception")}


@app.get("/api/doctors/{doctor_id}/availability")
def availability(doctor_id: int, date_: str = Query(..., alias="date"),
                 _: CurrentUser = Depends(current_user), conn: psycopg.Connection = Depends(db)):
    doctor = get_doctor(doctor_id)
    if not doctor:
        raise HTTPException(404, "Doctor not found.")
    return booking.day_availability(conn, doctor, _parse_date(date_))


# ---------------------------------------------------------------- patient

@app.get("/api/appointments/mine")
def my_appointments(user: CurrentUser = Depends(patient_only), conn: psycopg.Connection = Depends(db)):
    return {"appointments": booking.list_patient_appointments(conn, user.id)}


class ProposalIn(BaseModel):
    action: Literal["BOOK", "RESCHEDULE", "CANCEL"]
    doctor_id: int | None = None
    start: datetime | None = Field(None, description="Slot start, e.g. 2026-12-18T11:00")
    appointment_id: int | None = None
    reason: str | None = None


def _outcome(o: booking.Outcome, conn: psycopg.Connection | None = None, user: CurrentUser | None = None,
             user_text: str | None = None) -> dict:
    """Serialise an Outcome. With conn/user, also record it in the chat so the assistant remembers it."""
    out = {"ok": o.ok, "code": o.code, "message": o.message, "payload": o.payload, "changed": o.changed,
           "chat_messages": []}
    if conn is not None and user is not None:
        if user_text:
            out["chat_messages"].append(chat_store.add_message(conn, user.id, "user", user_text))
        out["chat_messages"].append(chat_store.add_message(conn, user.id, "assistant", o.message, o.payload))
    return out


@app.post("/api/proposals")
def create_proposal(body: ProposalIn, user: CurrentUser = Depends(patient_only),
                    conn: psycopg.Connection = Depends(db)):
    """Propose a change from structured data (e.g. tapping a suggested slot). Nothing is saved
    to appointments until /confirm. No AI call needed."""
    start = body.start.replace(tzinfo=None) if body.start else None
    if body.action == "BOOK":
        doctor = get_doctor(body.doctor_id) if body.doctor_id else None
        if not doctor or not start:
            raise HTTPException(400, "doctor_id and start are required to book.")
        return _outcome(booking.propose_booking(conn, user, doctor, start, body.reason), conn, user,
                        f"I'd like {fmt_dt_full(start)} with {doctor.name}.")

    appt, problem = booking.pick_patient_appointment(conn, user, body.appointment_id)
    if not appt or (body.appointment_id and appt["id"] != body.appointment_id):
        raise HTTPException(404, problem or "Appointment not found.")
    if body.action == "CANCEL":
        return _outcome(booking.propose_cancellation(conn, user, appt), conn, user,
                        f"Please cancel my appointment on {appt['label']}.")
    if not start:
        raise HTTPException(400, "start is required to reschedule.")
    return _outcome(booking.propose_reschedule(conn, user, appt, start), conn, user,
                    f"Please move my appointment to {fmt_dt_full(start)}.")


@app.get("/api/proposals/pending")
def pending_proposal(user: CurrentUser = Depends(patient_only), conn: psycopg.Connection = Depends(db)):
    return {"proposal": booking.get_pending_proposal(conn, user.id)}


@app.post("/api/proposals/{proposal_id}/confirm")
def confirm(proposal_id: int, user: CurrentUser = Depends(patient_only), conn: psycopg.Connection = Depends(db)):
    return _outcome(booking.confirm_proposal(conn, user, proposal_id), conn, user, "Confirm")


@app.post("/api/proposals/{proposal_id}/discard")
def discard(proposal_id: int, user: CurrentUser = Depends(patient_only), conn: psycopg.Connection = Depends(db)):
    return _outcome(booking.discard_proposal(conn, user, proposal_id), conn, user, "Cancel")


# ------------------------------------------------------------------- chat

class ChatIn(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)


@app.post("/api/chat")
def chat(body: ChatIn, user: CurrentUser = Depends(patient_only)):
    """Streams NDJSON events: status lines while working, then the assistant message."""
    def events():
        try:
            with get_conn() as conn:  # own connection: it must live as long as the stream
                for event in run_turn(conn, user, body.message):
                    yield json.dumps(event, default=str) + "\n"
        except Exception:
            log.exception("chat turn failed")
            yield json.dumps({"type": "error", "text": "Something went wrong on our side. Nothing was changed. "
                                                       "Please try again."}) + "\n"
            yield json.dumps({"type": "done"}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/chat/history")
def chat_history(user: CurrentUser = Depends(patient_only), conn: psycopg.Connection = Depends(db)):
    return {"messages": chat_store.history(conn, user.id),
            "pending_proposal": booking.get_pending_proposal(conn, user.id)}


@app.delete("/api/chat/history")
def chat_clear(user: CurrentUser = Depends(patient_only), conn: psycopg.Connection = Depends(db)):
    chat_store.clear(conn, user.id)
    return {"ok": True}


# -------------------------------------------------------------- reception

@app.get("/api/admin/appointments")
def admin_appointments(
    doctor_id: int | None = None,
    date_: str | None = Query(None, alias="date"),
    status: str | None = None,
    _: CurrentUser = Depends(reception_only),
    conn: psycopg.Connection = Depends(db),
):
    return {"appointments": booking.list_all_appointments(conn, doctor_id, _parse_date(date_), status)}


@app.get("/api/admin/changes")
def admin_changes(limit: int = 50, _: CurrentUser = Depends(reception_only), conn: psycopg.Connection = Depends(db)):
    return {"changes": booking.recent_changes(conn, min(max(limit, 1), 200))}


@app.post("/api/admin/appointments/{appointment_id}/cancel")
def admin_cancel(appointment_id: int, user: CurrentUser = Depends(reception_only),
                 conn: psycopg.Connection = Depends(db)):
    return _outcome(booking.reception_cancel(conn, user, appointment_id))


@app.post("/api/admin/reset")
def admin_reset(_: CurrentUser = Depends(reception_only), conn: psycopg.Connection = Depends(db)):
    reset_demo_data(conn)
    return {"ok": True, "message": "Demo data reset: 3 seed appointments restored, chats cleared."}


# ----------------------------------------------------------------- doctor

@app.get("/api/doctor/appointments")
def doctor_appointments(user: CurrentUser = Depends(doctor_only), conn: psycopg.Connection = Depends(db)):
    return {"doctor": get_doctor(user.doctor_id).to_dict(),
            "appointments": booking.list_all_appointments(conn, doctor_id=user.doctor_id)}


# --------------------------------------------------------------- web app
# The static frontend (../frontend) is served from the same origin, so one link serves
# both the UI and /api. Mounted last so every /api route above takes priority.
FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR") or Path(__file__).resolve().parents[2] / "frontend")
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    log.warning("Frontend folder not found at %s; serving the API only", FRONTEND_DIR)
