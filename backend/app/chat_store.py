"""Chat memory stored in Postgres, so the conversation survives refreshes and works on any device."""
from __future__ import annotations

import psycopg
from psycopg.types.json import Jsonb

from .booking import proposal_statuses


def _msg(row: dict) -> dict:
    return {
        "id": row["id"],
        "role": row["role"],
        "content": row["content"],
        "payload": row["payload"],
        "created_at": row["created_at"].isoformat(),
    }


def add_message(conn: psycopg.Connection, user_id: int, role: str, content: str, payload: dict | None = None) -> dict:
    row = conn.execute(
        "INSERT INTO chat_messages (user_id, role, content, payload) VALUES (%s, %s, %s, %s) RETURNING *",
        (user_id, role, content, Jsonb(payload) if payload is not None else None),
    ).fetchone()
    return _msg(row)


def history(conn: psycopg.Connection, user_id: int, limit: int = 100) -> list[dict]:
    """Messages oldest-first, with each confirmation card's *current* status filled in."""
    rows = conn.execute(
        "SELECT * FROM (SELECT * FROM chat_messages WHERE user_id = %s ORDER BY id DESC LIMIT %s) t ORDER BY id",
        (user_id, limit),
    ).fetchall()
    msgs = [_msg(r) for r in rows]
    ids = [m["payload"]["proposal"]["id"] for m in msgs
           if m["payload"] and m["payload"].get("kind") == "proposal"]
    statuses = proposal_statuses(conn, ids)
    for m in msgs:
        p = m["payload"]
        if p and p.get("kind") == "proposal" and p["proposal"]["id"] in statuses:
            p["proposal"]["status"] = statuses[p["proposal"]["id"]]
    return msgs


def recent_for_llm(conn: psycopg.Connection, user_id: int, before_id: int, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        """SELECT role, content FROM (
               SELECT id, role, content FROM chat_messages WHERE user_id = %s AND id < %s
               ORDER BY id DESC LIMIT %s) t ORDER BY id""",
        (user_id, before_id, limit),
    ).fetchall()
    return [{"role": r["role"], "content": r["content"][:700]} for r in rows]


def clear(conn: psycopg.Connection, user_id: int) -> None:
    with conn.transaction():
        conn.execute("DELETE FROM chat_messages WHERE user_id = %s", (user_id,))
        conn.execute(
            "UPDATE proposals SET status = 'DISCARDED', resolved_at = now() WHERE patient_id = %s AND status = 'PENDING'",
            (user_id,),
        )
