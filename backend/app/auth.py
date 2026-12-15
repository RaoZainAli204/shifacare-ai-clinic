"""Login, sign-up, logout and 'me'.

Security notes:
- Sign-up always creates a *patient*. Role/doctor fields in the request are ignored, and the
  staff domain (@shifacare.example) cannot be registered.
- Passwords: PBKDF2-SHA256 (310k rounds, random salt); old hashes are upgraded on login.
- Login failures return one generic message and take the same time for unknown emails,
  so emails cannot be enumerated through login.
- Brute force: failed logins are throttled per IP+email, per IP and per email; sign-ups per IP.
- Tokens: signed HS256 JWT with expiry, issuer and a unique id (jti). Logout revokes that one
  token server-side; other devices stay logged in (demo accounts must work everywhere).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from .clinic import DAY_NAMES, DOCTORS, MONTH_WORDS
from .deps import bearer_claims, current_user, db
from .models import CurrentUser
from .ratelimit import SlidingCounter
from .security import DUMMY_HASH, create_token, hash_password, needs_rehash, verify_password

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])

STAFF_DOMAIN = "shifacare.example"
EMAIL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._%+\-]{0,62}[a-z0-9_%+\-])?@(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]{0,58}[A-Za-z.]$")
RESERVED_NAME_WORDS = (
    {"dr", "doctor", "reception", "receptionist", "admin", "administrator", "shifacare", "clinic", "staff",
     "system", "nurse", "support", "assistant"}
    | {w.lower() for d in DOCTORS for w in d.name.replace(".", "").split()}
    | {d.lower() for d in DAY_NAMES} | set(MONTH_WORDS)
)
COMMON_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123",
    "qwertyuiop", "11111111", "abc12345", "abcd1234", "iloveyou1", "welcome1", "letmein1", "admin123",
    "demo1234", "pakistan1", "pakistan123", "shifacare1", "passw0rd", "p@ssw0rd", "1q2w3e4r",
}

GENERIC_LOGIN_ERROR = "Incorrect email or password."

# throttles (sliding windows)
login_fail_ip_email = SlidingCounter(limit=8, window_seconds=15 * 60)
login_fail_ip = SlidingCounter(limit=40, window_seconds=15 * 60)
login_fail_email = SlidingCounter(limit=30, window_seconds=15 * 60)
signup_ip = SlidingCounter(limit=10, window_seconds=60 * 60)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _too_many(seconds: int) -> HTTPException:
    minutes = max(1, round(seconds / 60))
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                         f"Too many attempts. Please wait about {minutes} minute(s) and try again.",
                         headers={"Retry-After": str(seconds)})


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def validate_email(email: str) -> str | None:
    if not EMAIL_RE.match(email) or ".." in email or len(email) > 254:
        return "Please enter a valid email address."
    if email.endswith("@" + STAFF_DOMAIN) or email.endswith("." + STAFF_DOMAIN):
        return "This email domain is reserved for clinic staff and demo accounts."
    return None


def validate_name(name: str) -> str | None:
    if not NAME_RE.match(name) or "  " in name:
        return "Please enter your full name using letters only (2-60 characters)."
    words = {w.strip(".'-").lower() for w in name.split()}
    if words & RESERVED_NAME_WORDS:
        return "That name can't be used. Please enter your own name."
    return None


def validate_password(password: str, email: str, name: str) -> str | None:
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if len(password) > 128:
        return "Password must be at most 128 characters."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    if password.lower() in COMMON_PASSWORDS or len(set(password)) < 4:
        return "That password is too easy to guess. Please choose a stronger one."
    local = email.split("@")[0]
    if len(local) >= 4 and local in password.lower():
        return "Password must not contain your email address."
    if any(len(w) >= 4 and w.lower() in password.lower() for w in name.split()):
        return "Password must not contain your name."
    return None


def _session(user: CurrentUser) -> dict:
    token, _, exp = create_token(user.id, user.role)
    return {"token": token, "token_type": "bearer", "expires_at": exp.isoformat(), "user": user.to_dict()}


# ------------------------------------------------------------------ routes

class LoginIn(BaseModel):
    email: str = Field(..., max_length=254)
    password: str = Field(..., max_length=128)


@router.post("/login")
def login(body: LoginIn, request: Request, conn: psycopg.Connection = Depends(db)):
    email, ip = normalize_email(body.email), _client_ip(request)
    for counter, key in ((login_fail_ip_email, f"{ip}|{email}"), (login_fail_ip, ip), (login_fail_email, email)):
        if counter.blocked(key):
            log.warning("login throttled ip=%s email=%s", ip, email)
            raise _too_many(counter.retry_after(key))

    row = conn.execute(
        "SELECT id, email, full_name, role, doctor_id, password_hash FROM users WHERE lower(email) = %s", (email,)
    ).fetchone()
    ok = verify_password(body.password, row["password_hash"] if row else DUMMY_HASH)
    if not row or not ok:
        login_fail_ip_email.hit(f"{ip}|{email}")
        login_fail_ip.hit(ip)
        login_fail_email.hit(email)
        log.info("login failed ip=%s email=%s", ip, email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, GENERIC_LOGIN_ERROR)

    login_fail_ip_email.reset(f"{ip}|{email}")
    if needs_rehash(row["password_hash"]):
        conn.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hash_password(body.password), row["id"]))
    user = CurrentUser(**{k: row[k] for k in ("id", "email", "full_name", "role", "doctor_id")})
    log.info("login ok user=%s role=%s ip=%s", user.id, user.role, ip)
    return _session(user)


class SignupIn(BaseModel):
    # Only these fields are read. Anything else (e.g. "role": "reception") is ignored.
    full_name: str = Field(..., max_length=80)
    email: str = Field(..., max_length=254)
    password: str = Field(..., max_length=128)
    confirm_password: str | None = Field(None, max_length=128)


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(body: SignupIn, request: Request, conn: psycopg.Connection = Depends(db)):
    ip = _client_ip(request)
    if not signup_ip.allow(ip):
        log.warning("signup throttled ip=%s", ip)
        raise _too_many(signup_ip.retry_after(ip))

    name = " ".join(body.full_name.split())
    email = normalize_email(body.email)
    errors = {}
    if (e := validate_name(name)):
        errors["full_name"] = e
    if (e := validate_email(email)):
        errors["email"] = e
    if (e := validate_password(body.password, email, name)):
        errors["password"] = e
    if body.confirm_password is not None and body.confirm_password != body.password:
        errors["confirm_password"] = "Passwords do not match."
    if errors:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"message": next(iter(errors.values())), "fields": errors})

    try:
        row = conn.execute(
            """INSERT INTO users (email, password_hash, full_name, role)
               VALUES (%s, %s, %s, 'patient')
               RETURNING id, email, full_name, role, doctor_id""",
            (email, hash_password(body.password), name),
        ).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            {"message": "An account with this email already exists. Please log in.",
                             "fields": {"email": "An account with this email already exists."}})
    user = CurrentUser(**row)
    log.info("signup ok user=%s ip=%s", user.id, ip)
    return _session(user)


@router.get("/me")
def me(user: CurrentUser = Depends(current_user)):
    return {"user": user.to_dict()}


@router.post("/logout")
def logout(claims: dict = Depends(bearer_claims), user: CurrentUser = Depends(current_user),
           conn: psycopg.Connection = Depends(db)):
    """Revoke this token only (other devices stay logged in)."""
    exp = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    with conn.transaction():
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at < now()")
        conn.execute(
            "INSERT INTO revoked_tokens (jti, user_id, expires_at) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (claims["jti"], user.id, exp),
        )
    log.info("logout user=%s", user.id)
    return {"ok": True}
