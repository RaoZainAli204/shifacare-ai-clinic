"""FastAPI dependencies: database connection and the logged-in user from the JWT."""
from __future__ import annotations

from typing import Iterator

import psycopg
from fastapi import Depends, HTTPException, Request, status

from .db import ensure_db_ready, get_conn
from .models import CurrentUser
from .security import decode_token


def db() -> Iterator[psycopg.Connection]:
    ensure_db_ready()
    with get_conn() as conn:
        yield conn


def current_user(request: Request, conn: psycopg.Connection = Depends(db)) -> CurrentUser:
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else ""
    claims = decode_token(token) if token else None
    if not claims:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in again.")
    row = conn.execute(
        "SELECT id, email, full_name, role, doctor_id FROM users WHERE id = %s", (int(claims["sub"]),)
    ).fetchone()
    if not row:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please log in again.")
    return CurrentUser(**row)


def require_role(*roles: str):
    def checker(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You don't have access to this page.")
        return user

    return checker


patient_only = require_role("patient")
reception_only = require_role("reception")
doctor_only = require_role("doctor")
