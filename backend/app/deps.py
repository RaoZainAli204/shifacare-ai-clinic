"""FastAPI dependencies: database connection and the logged-in user from the JWT."""
from __future__ import annotations

from typing import Iterator

import psycopg
from fastapi import Depends, HTTPException, Request, status

from .db import ensure_db_ready, get_conn
from .models import CurrentUser
from .security import decode_token

LOGIN_AGAIN = "Your session has expired. Please log in again."


def db() -> Iterator[psycopg.Connection]:
    ensure_db_ready()
    with get_conn() as conn:
        yield conn


def bearer_claims(request: Request) -> dict:
    header = request.headers.get("authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    claims = decode_token(token) if token else None
    if not claims:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, LOGIN_AGAIN, headers={"WWW-Authenticate": "Bearer"})
    return claims


def current_user(claims: dict = Depends(bearer_claims), conn: psycopg.Connection = Depends(db)) -> CurrentUser:
    try:
        user_id = int(claims["sub"])
    except (TypeError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, LOGIN_AGAIN)
    row = conn.execute(
        """SELECT u.id, u.email, u.full_name, u.role, u.doctor_id,
                  EXISTS (SELECT 1 FROM revoked_tokens r WHERE r.jti = %s) AS revoked
           FROM users u WHERE u.id = %s""",
        (claims["jti"], user_id),
    ).fetchone()
    if not row or row["revoked"] or row["role"] != claims.get("role"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, LOGIN_AGAIN, headers={"WWW-Authenticate": "Bearer"})
    return CurrentUser(**{k: row[k] for k in ("id", "email", "full_name", "role", "doctor_id")})


def require_role(*roles: str):
    def checker(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You don't have access to this page.")
        return user

    return checker


patient_only = require_role("patient")
reception_only = require_role("reception")
doctor_only = require_role("doctor")
