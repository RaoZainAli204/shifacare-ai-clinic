-- ShifaCare schema. Safe to run many times (idempotent).

CREATE TABLE IF NOT EXISTS doctors (
    id          INTEGER PRIMARY KEY,
    slug        TEXT UNIQUE NOT NULL,
    name        TEXT NOT NULL,
    speciality  TEXT NOT NULL,
    days_label  TEXT NOT NULL,
    start_time  TIME NOT NULL,
    end_time    TIME NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id             SERIAL PRIMARY KEY,
    email          TEXT UNIQUE NOT NULL,
    password_hash  TEXT NOT NULL,
    full_name      TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('patient', 'reception', 'doctor')),
    doctor_id      INTEGER REFERENCES doctors(id)
);

CREATE TABLE IF NOT EXISTS appointments (
    id          SERIAL PRIMARY KEY,
    doctor_id   INTEGER NOT NULL REFERENCES doctors(id),
    patient_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    start_at    TIMESTAMP NOT NULL,              -- clinic local time (Asia/Karachi)
    status      TEXT NOT NULL DEFAULT 'BOOKED' CHECK (status IN ('BOOKED', 'CANCELLED')),
    reason      TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The database itself guarantees a doctor can never hold two BOOKED rows for the same slot,
-- even if two patients press Confirm at the same moment.
CREATE UNIQUE INDEX IF NOT EXISTS uq_appointments_doctor_slot_booked
    ON appointments (doctor_id, start_at) WHERE status = 'BOOKED';
CREATE INDEX IF NOT EXISTS ix_appointments_patient ON appointments (patient_id, start_at);

CREATE TABLE IF NOT EXISTS change_log (
    id              SERIAL PRIMARY KEY,
    appointment_id  INTEGER NOT NULL REFERENCES appointments(id) ON DELETE CASCADE,
    action          TEXT NOT NULL CHECK (action IN ('CREATED', 'RESCHEDULED', 'CANCELLED')),
    old_start       TIMESTAMP,
    new_start       TIMESTAMP,
    by_user_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    by_role         TEXT NOT NULL,
    note            TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_change_log_appointment ON change_log (appointment_id, created_at);

-- A change the assistant has proposed and the patient has not confirmed yet.
CREATE TABLE IF NOT EXISTS proposals (
    id              SERIAL PRIMARY KEY,
    patient_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action          TEXT NOT NULL CHECK (action IN ('BOOK', 'RESCHEDULE', 'CANCEL')),
    appointment_id  INTEGER REFERENCES appointments(id) ON DELETE CASCADE,
    doctor_id       INTEGER NOT NULL REFERENCES doctors(id),
    old_start       TIMESTAMP,
    new_start       TIMESTAMP,
    reason          TEXT,
    status          TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK (status IN ('PENDING', 'CONFIRMED', 'DISCARDED', 'SUPERSEDED', 'FAILED')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_proposals_patient ON proposals (patient_id, status);

CREATE TABLE IF NOT EXISTS chat_messages (
    id          SERIAL PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content     TEXT NOT NULL,
    payload     JSONB,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_chat_messages_user ON chat_messages (user_id, id);

-- Logged-out tokens (per device). Rows are deleted once the token would have expired anyway.
CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti         TEXT PRIMARY KEY,
    user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
    expires_at  TIMESTAMPTZ NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_lower ON users (lower(email));

-- Supabase exposes the public schema through its REST API. Turning on RLS with no
-- policies blocks that path entirely; this backend connects as the table owner.
ALTER TABLE doctors       ENABLE ROW LEVEL SECURITY;
ALTER TABLE users         ENABLE ROW LEVEL SECURITY;
ALTER TABLE appointments  ENABLE ROW LEVEL SECURITY;
ALTER TABLE change_log    ENABLE ROW LEVEL SECURITY;
ALTER TABLE proposals     ENABLE ROW LEVEL SECURITY;
ALTER TABLE chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE revoked_tokens ENABLE ROW LEVEL SECURITY;
