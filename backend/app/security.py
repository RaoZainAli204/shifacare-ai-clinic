"""Password hashing (PBKDF2-SHA256, stdlib) and JWT session tokens."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from .config import settings

PBKDF2_ITERATIONS = 310_000  # OWASP-recommended range for PBKDF2-SHA256
JWT_ISSUER = "shifacare-api"
JWT_ALGORITHM = "HS256"


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations, base64.b64encode(salt).decode(), base64.b64encode(digest).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, digest_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(salt_b64), int(iterations)
        )
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except Exception:
        return False


def needs_rehash(stored: str) -> bool:
    try:
        return int(stored.split("$")[1]) < PBKDF2_ITERATIONS
    except Exception:
        return True


# Used to spend the same time on unknown emails as on real ones (no user enumeration by timing).
DUMMY_HASH = hash_password("not-a-real-password-" + uuid.uuid4().hex)


def create_token(user_id: int, role: str) -> tuple[str, str, datetime]:
    """Return (token, jti, expires_at)."""
    now = datetime.now(timezone.utc)
    exp = now + timedelta(hours=settings.jwt_hours)
    jti = uuid.uuid4().hex
    payload = {"sub": str(user_id), "role": role, "iat": now, "exp": exp, "jti": jti, "iss": JWT_ISSUER}
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM), jti, exp


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(
            token, settings.jwt_secret, algorithms=[JWT_ALGORITHM], issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "jti", "iss"]},
        )
    except jwt.PyJWTError:
        return None
