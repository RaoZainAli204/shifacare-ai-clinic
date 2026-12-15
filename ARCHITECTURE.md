# ShifaCare AI Clinic: Architecture

## Stack

| Layer | Choice |
|---|---|
| Backend | **Python 3.12 + FastAPI** (REST API, JSON) |
| Database | **Supabase Postgres**, accessed directly with `psycopg 3` (real transactions + unique index) |
| AI | **Groq free tier**: `openai/gpt-oss-120b`, falling back to `openai/gpt-oss-20b` (separate quota). Any OpenAI-compatible API works via env vars |
| Hosting | **Vercel**: frontend + FastAPI as a Python serverless function under `/api/*` |
| Auth | Email + password (PBKDF2 hash in DB) → JWT bearer token, stored by the frontend |

## The one rule everything follows

> The AI only **understands** the request and **chooses a tool**. Checking availability,
> blocking double bookings and saving changes are done by backend code and the database.

```
Patient types  ──►  /api/chat  ──►  LLM picks a tool (propose_reschedule, check_availability …)
                                         │
                                         ▼
                              booking.py (plain Python)
                     working day? inside hours? 30-min slot? not past? free?
                                         │
                   ┌─────────────────────┴─────────────────────┐
             rule broken / slot taken                       all good
         "already booked" + real free slots        pending row in `proposals` table
                                                   + Confirm / Cancel card
                                                              │
                                     patient presses Confirm  ▼
                               POST /api/proposals/{id}/confirm
                    re-checks every rule in a transaction → UPDATE/INSERT appointment
                    → change_log row → UNIQUE(doctor_id, start_at) WHERE status='BOOKED'
                      is the final guard against two patients confirming at once
```

Nothing touches the `appointments` table until the patient confirms.

## Backend layout (`backend/app/`)

| File | Responsibility |
|---|---|
| `config.py` | All env settings. **`CLINIC_TODAY` lives only here**; `clinic_today()` / `clinic_now()` everywhere else |
| `clinic.py` | Doctors, working days/hours, slot rules, date words → dates (`kal`, `parson`, `Friday`, `next Monday`), times (`4` → 16:00), formatting |
| `schema.sql` | Tables + unique index + RLS (blocks Supabase's public REST access) |
| `seed.py` | Demo users (Demo123!), the 3 seed appointments, **Reset demo data** |
| `booking.py` | The booking service: availability, nearest free slots, propose / confirm / discard, history |
| `security.py` | Password hashing, JWT |
| `deps.py` | DB connection + logged-in user + role guards (patient / reception / doctor) |
| `main.py` | HTTP routes |
| `ai/llm.py` | OpenAI-compatible client, model/provider fallback, no retries on 429 (switch model instead) |
| `ai/guards.py` | Before the AI: emergency → 1122, privacy probes, plain yes/no on a pending change |
| `ai/prompts.py` | System prompt rebuilt every turn: 14-day calendar, doctors, patient's own appointments, pending change |
| `ai/tools.py` | 8 tools wrapping `booking.py`; they yield progress lines; propose/confirm results end the turn |
| `ai/agent.py` | Per-message loop (max 4 model calls) streaming NDJSON events |
| `chat_store.py` | Chat memory in Postgres (survives refresh, any device) |

## Database

```
doctors        (id, slug, name, speciality, days_label, start_time, end_time)
users          (id, email UNIQUE, password_hash, full_name, role, doctor_id)
appointments   (id, doctor_id, patient_id, start_at, status BOOKED|CANCELLED, reason, created_at, updated_at)
               UNIQUE (doctor_id, start_at) WHERE status = 'BOOKED'
change_log     (id, appointment_id, action CREATED|RESCHEDULED|CANCELLED, old_start, new_start, by_user_id, by_role, note, created_at)
proposals      (id, patient_id, action BOOK|RESCHEDULE|CANCEL, appointment_id, doctor_id, old_start, new_start,
                status PENDING|CONFIRMED|DISCARDED|SUPERSEDED|FAILED)
chat_messages  (id, user_id, role user|assistant, content, payload JSONB, created_at)
```

Tables are created and seeded automatically on the first request. `start_at` is clinic local time (Asia/Karachi).

## API

| Method & path | Who | Purpose |
|---|---|---|
| `GET /api/health` | any | DB check |
| `GET /api/config` | any | Clinic date label ("Clinic date: Tue 15 Dec 2026"), doctors + hours |
| `POST /api/auth/signup` | any | `{full_name, email, password, confirm_password?}` → 201 `{token, expires_at, user}` (always a patient) |
| `POST /api/auth/login` | any | `{email, password}` → `{token, expires_at, user}` |
| `GET /api/auth/me` | logged in | Current user |
| `POST /api/auth/logout` | logged in | Revokes this token (other devices stay logged in) |
| `GET /api/schedule?date=` | logged in | Slot grid per doctor (patient names only for reception) |
| `GET /api/doctors/{id}/availability?date=` | logged in | Free/booked slots for one doctor/day |
| `GET /api/appointments/mine` | patient | My appointments + change history |
| `POST /api/proposals` | patient | `{action, doctor_id, start, appointment_id}` → confirmation card, or "unavailable" + alternatives |
| `GET /api/proposals/pending` | patient | Current pending proposal |
| `POST /api/proposals/{id}/confirm` | patient | Apply the change (all checks re-run) |
| `POST /api/proposals/{id}/discard` | patient | Cancel / "No" (nothing changes) |
| `GET /api/admin/appointments?doctor_id=&date=&status=` | reception | All appointments with patient, doctor, status, history |
| `GET /api/admin/changes` | reception | Recent change log ("Rescheduled from Thu 17 Dec 11:00 by patient") |
| `POST /api/admin/appointments/{id}/cancel` | reception | Cancel from the desk |
| `POST /api/admin/reset` | reception | **Reset demo data** |
| `GET /api/doctor/appointments` | doctor | Own schedule (bonus screen) |
| `POST /api/chat` | patient | Streams progress lines ("Checking Dr. Nadia's availability on Friday 18 December…") then the reply/card |
| `GET /api/chat/history` | patient | Conversation memory |

All patient routes take the patient from the JWT, never from a request body or AI output,
so one patient can never read or change another patient's data.

## AI agent

```
message ─► guards (no AI): emergency → 1122 · "yes"/"no" with a pending change → confirm/discard · privacy probe → refuse
        ─► LLM + tools loop: list_doctors, get_my_appointments, check_availability,
           propose_booking / propose_reschedule / propose_cancellation  (→ confirmation card, ends turn)
           confirm_pending_change / discard_pending_change  (only for a card shown in an EARLIER message)
        ─► NDJSON stream: {"type":"status"} … {"type":"message"} {"type":"appointments_changed"} {"type":"done"}
```

The AI never sees or writes SQL, never receives a patient id, and cannot approve its own proposal.
Typical cost: 1 model call per message; yes/no, emergency and privacy replies cost 0.

## Guardrails, security and fallbacks

| Layer | What it stops |
|---|---|
| Per-user rate limit (10 msgs/min) | Spam draining the AI quota |
| Emergency check (before AI) | Booking instead of "call 1122 now" |
| Medical-advice check (before AI) + output filter | Diagnoses, medicine names, doses |
| Privacy check (before AI) + output filter on other patients' names | Leaking other patients |
| Prompt scope rule | Off-topic chat (answers with a fixed "appointments only" line) |
| Tools scoped to the session patient | Acting on another patient's booking |
| Propose → confirm in a later message / button | AI changing data without consent |
| Rules re-checked at confirm + `UNIQUE(doctor, start)` + one booking per patient per slot + max 5 upcoming | Double / overlapping bookings, hoarding |
| Key rotation (`AI_API_KEYS`) + model fallback + cooldown on exhausted keys | Free-tier limits |
| AI failure → clear message, nothing changed | Silent failures |

Every turn is logged (`turn user=… path=… tools=[…] secs=…`), every AI call logs the key/model used and tokens.
`scripts/eval_agent.py` runs 20 live checks (all PDF tests + attacks) against the real model.

No RAG: the knowledge is three doctors and a few rules, and it changes with every booking, so it is
read live from the database through tools rather than retrieved from documents.

## Auth security

- Sign-up always creates a patient; `role`/`doctor_id` in the body are ignored; `@shifacare.example` is reserved.
- Validation: email format; name letters only and not a doctor/staff/clinic word; password 8-128 chars with a letter
  and a digit, not common, not containing the name or email; optional `confirm_password` must match.
- PBKDF2-SHA256, 310k iterations, random salt; older hashes upgraded on login.
- Login: one generic error, same timing for unknown emails; failures throttled per IP+email (8/15 min),
  per IP (40) and per email (30) → 429 with `Retry-After`. Sign-ups: 10 per IP per hour.
- JWT HS256 with `exp`, `iss`, `jti`; role must still match the database; logout revokes the `jti`.
- Security headers (nosniff, frame DENY, HSTS, no-store on API), parameterised SQL everywhere,
  RLS on all tables. Errors always look like `{"detail": "...", "fields": {...}}`.

## Response shapes the frontend renders

Every propose/confirm call returns `{ok, code, message, payload, changed}`:

- `payload.kind = "proposal"`: show the card with old → new and **Confirm** / **Cancel** buttons (`proposal.id`).
- `payload.kind = "unavailable"`: show `message` + clickable `alternatives[]` (each has `doctor_id`, `start`, `label`).
  Tapping one calls `POST /api/proposals` with the same `action` / `appointment_id`.
- `payload.kind = "result"`: success; refresh *My appointments* when `changed` is true.
- `code` values: `PROPOSED`, `CONFIRMED`, `DISCARDED`, `TAKEN`, `CLINIC_CLOSED`, `DOCTOR_OFF`,
  `OUTSIDE_HOURS`, `NOT_ON_SLOT`, `PAST`, `PATIENT_BUSY`, `SAME_SLOT`.

## Deployment (Railway + Supabase)

- One Railway service builds the root `Dockerfile`: FastAPI serves the API under `/api` and the
  static frontend (`frontend/`) at `/`, so there is one origin and no CORS. Healthcheck: `/api/config`.
- Railway variables: `DATABASE_URL` (Supabase **transaction pooler** URI, port 6543), `JWT_SECRET`,
  `CLINIC_TODAY`, `AI_API_KEY`, `AI_API_KEYS`, `AI_FALLBACK_API_KEY` (+ optional `AI_MODEL`, `AI_BASE_URL`).
  Secrets live only there and in the git-ignored `backend/.env`.
- On start the app applies `schema.sql` only when its fingerprint (stored as a comment on `doctors`)
  changed, with a 10 s lock timeout, so restarts never queue behind live traffic.
- Pushing to `main` redeploys.

## Tests

- `pip install -r backend/requirements-dev.txt`, then `pytest` in `backend/`: 39 tests (clinic rules,
  guards, auth, API flow, agent with a scripted fake LLM). They run on a throwaway embedded Postgres
  (pgserver); set `TEST_DATABASE_URL` to use another database.
- `python tests/e2e_browser.py [BASE_URL]`: real Chrome (Playwright) through all four judge tests,
  booking form, sign-up, doctor view, session, reset, mobile layout and console/CSP errors (24 checks).
  Without a URL it starts its own server on a local Postgres; it uses the real AI for 3 messages.
