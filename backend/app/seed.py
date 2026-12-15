"""Demo accounts, doctors and the three seeded appointments. Also the 'Reset demo data' logic."""
from __future__ import annotations

from datetime import datetime

import psycopg

from .clinic import DOCTORS
from .security import hash_password, verify_password

DEMO_PASSWORD = "Demo123!"

# (email, full name, role, doctor slug)
DEMO_USERS: list[tuple[str, str, str, str | None]] = [
    ("reception@shifacare.example", "Reception Desk", "reception", None),
    ("bilal@shifacare.example", "Bilal Hassan", "patient", None),
    ("usama@shifacare.example", "Usama Tariq", "patient", None),
    ("rabia@shifacare.example", "Rabia Anwar", "patient", None),
    ("hira@shifacare.example", "Hira Siddiqui", "patient", None),
    ("nadia@shifacare.example", "Dr. Nadia Rehman", "doctor", "nadia"),
    ("kashif@shifacare.example", "Dr. Kashif Mir", "doctor", "kashif"),
    ("amna@shifacare.example", "Dr. Amna Farooq", "doctor", "amna"),
]

# (patient email, doctor slug, start, reason)
SEED_APPOINTMENTS: list[tuple[str, str, datetime, str | None]] = [
    ("bilal@shifacare.example", "nadia", datetime(2026, 12, 17, 11, 0), None),
    ("usama@shifacare.example", "kashif", datetime(2026, 12, 16, 16, 0), None),
    ("rabia@shifacare.example", "amna", datetime(2026, 12, 17, 11, 0), "For her child"),
]


def ensure_reference_data(conn: psycopg.Connection, force_passwords: bool = False) -> None:
    """Upsert doctors and demo users. Passwords are (re)set when missing or wrong."""
    for d in DOCTORS:
        conn.execute(
            """
            INSERT INTO doctors (id, slug, name, speciality, days_label, start_time, end_time)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET slug = EXCLUDED.slug, name = EXCLUDED.name,
                speciality = EXCLUDED.speciality, days_label = EXCLUDED.days_label,
                start_time = EXCLUDED.start_time, end_time = EXCLUDED.end_time
            """,
            (d.id, d.slug, d.name, d.speciality, d.days_label, d.start, d.end),
        )
    doctor_ids = {d.slug: d.id for d in DOCTORS}
    existing = {
        r["email"]: r
        for r in conn.execute("SELECT id, email, password_hash FROM users").fetchall()
    }
    for email, name, role, doc_slug in DEMO_USERS:
        doctor_id = doctor_ids.get(doc_slug) if doc_slug else None
        row = existing.get(email)
        if row is None:
            conn.execute(
                "INSERT INTO users (email, password_hash, full_name, role, doctor_id) VALUES (%s, %s, %s, %s, %s)",
                (email, hash_password(DEMO_PASSWORD), name, role, doctor_id),
            )
            continue
        conn.execute(
            "UPDATE users SET full_name = %s, role = %s, doctor_id = %s WHERE id = %s",
            (name, role, doctor_id, row["id"]),
        )
        if force_passwords and not verify_password(DEMO_PASSWORD, row["password_hash"]):
            conn.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (hash_password(DEMO_PASSWORD), row["id"]),
            )


def _insert_seed_appointments(conn: psycopg.Connection) -> None:
    users = {r["email"]: r["id"] for r in conn.execute("SELECT id, email FROM users").fetchall()}
    doctor_ids = {d.slug: d.id for d in DOCTORS}
    for email, slug, start, reason in SEED_APPOINTMENTS:
        appt = conn.execute(
            """INSERT INTO appointments (doctor_id, patient_id, start_at, status, reason)
               VALUES (%s, %s, %s, 'BOOKED', %s) RETURNING id""",
            (doctor_ids[slug], users[email], start, reason),
        ).fetchone()
        conn.execute(
            """INSERT INTO change_log (appointment_id, action, old_start, new_start, by_user_id, by_role, note)
               VALUES (%s, 'CREATED', NULL, %s, NULL, 'system', 'Seed data')""",
            (appt["id"], start),
        )


def seed_appointments_if_empty(conn: psycopg.Connection) -> None:
    """First run only: a brand-new database gets the seed appointments."""
    has_any = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM appointments) OR EXISTS (SELECT 1 FROM chat_messages) AS x"
    ).fetchone()["x"]
    if not has_any:
        _insert_seed_appointments(conn)


def reset_demo_data(conn: psycopg.Connection) -> None:
    """Delete all appointments, proposals, history and chats; restore exactly the seed data."""
    with conn.transaction():
        conn.execute(
            "TRUNCATE chat_messages, proposals, change_log, appointments RESTART IDENTITY CASCADE"
        )
        ensure_reference_data(conn, force_passwords=True)
        _insert_seed_appointments(conn)
