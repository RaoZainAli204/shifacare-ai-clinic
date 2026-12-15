"""Login / sign-up / logout security tests. Needs DATABASE_URL."""
import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL") and not os.path.exists(".env"),
                                reason="DATABASE_URL not configured")

from app import auth  # noqa: E402
from app.config import settings  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def fresh_throttles():
    for c in (auth.login_fail_ip_email, auth.login_fail_ip, auth.login_fail_email, auth.signup_ip):
        c._hits.clear()
    yield


def new_email():
    return f"test.{uuid.uuid4().hex[:10]}@gmail.com"


def signup(client, **kw):
    body = {"full_name": "Sara Khan", "email": new_email(), "password": "Clinic2026x"} | kw
    return client.post("/api/auth/signup", json=body)


def H(token):
    return {"Authorization": f"Bearer {token}"}


def test_signup_creates_patient_and_logs_in(client):
    email = new_email()
    r = signup(client, email=email.upper(), role="reception", doctor_id=1)  # role injection ignored
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["user"]["role"] == "patient" and data["user"]["email"] == email
    assert data["user"]["doctor_id"] is None
    tok = data["token"]
    assert client.get("/api/auth/me", headers=H(tok)).json()["user"]["full_name"] == "Sara Khan"
    assert client.get("/api/appointments/mine", headers=H(tok)).json()["appointments"] == []
    assert client.get("/api/admin/appointments", headers=H(tok)).status_code == 403
    assert client.post("/api/admin/reset", headers=H(tok)).status_code == 403
    # can log in again, email is case-insensitive
    assert client.post("/api/auth/login", json={"email": f"  {email.title()} ", "password": "Clinic2026x"}).status_code == 200
    # duplicate (any case) -> 409
    r = signup(client, email=email.upper())
    assert r.status_code == 409 and "already exists" in r.json()["detail"]


@pytest.mark.parametrize("kw,field", [
    ({"email": "not-an-email"}, "email"),
    ({"email": "x@shifacare.example"}, "email"),
    ({"email": "bilal@shifacare.example"}, "email"),
    ({"password": "short1"}, "password"),
    ({"password": "onlyletters"}, "password"),
    ({"password": "12345678"}, "password"),
    ({"password": "password1"}, "password"),
    ({"password": "aaaaaaa1"}, "password"),
    ({"full_name": "Dr. Nadia Rehman"}, "full_name"),
    ({"full_name": "Reception"}, "full_name"),
    ({"full_name": "<script>alert(1)</script>"}, "full_name"),
    ({"full_name": "Robert'); DROP TABLE users;--"}, "full_name"),
    ({"confirm_password": "Different99"}, "confirm_password"),
])
def test_signup_validation(client, kw, field):
    r = signup(client, **kw)
    assert r.status_code == 400, r.text
    assert field in r.json()["fields"]


def test_password_not_containing_name_or_email(client):
    r = signup(client, full_name="Sara Khan", password="sarakhan2026")
    assert r.status_code == 400 and "password" in r.json()["fields"]


def test_login_errors_are_generic_and_throttled(client):
    bad_pw = client.post("/api/auth/login", json={"email": "bilal@shifacare.example", "password": "wrong-Pass1"})
    no_user = client.post("/api/auth/login", json={"email": "nobody@gmail.com", "password": "wrong-Pass1"})
    assert bad_pw.status_code == no_user.status_code == 401
    assert bad_pw.json()["detail"] == no_user.json()["detail"] == "Incorrect email or password."
    for _ in range(8):
        client.post("/api/auth/login", json={"email": "hira@shifacare.example", "password": "nope-Nope1"})
    r = client.post("/api/auth/login", json={"email": "hira@shifacare.example", "password": "Demo123!"})
    assert r.status_code == 429 and "Retry-After" in r.headers  # even the right password waits
    auth.login_fail_ip_email._hits.clear()
    assert client.post("/api/auth/login", json={"email": "hira@shifacare.example", "password": "Demo123!"}).status_code == 200


def test_demo_password_case_sensitive(client):
    assert client.post("/api/auth/login", json={"email": "bilal@shifacare.example", "password": "demo123!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "bilal@shifacare.example", "password": "Demo123!"}).status_code == 200


def test_logout_revokes_only_that_token(client):
    login = lambda: client.post("/api/auth/login", json={"email": "usama@shifacare.example", "password": "Demo123!"}).json()["token"]  # noqa: E731
    phone, laptop = login(), login()
    assert client.post("/api/auth/logout", headers=H(phone)).json()["ok"]
    assert client.get("/api/auth/me", headers=H(phone)).status_code == 401
    assert client.get("/api/auth/me", headers=H(laptop)).status_code == 200  # other device still works


def test_forged_tokens_rejected(client):
    good = client.post("/api/auth/login", json={"email": "bilal@shifacare.example", "password": "Demo123!"}).json()["token"]
    claims = jwt.decode(good, options={"verify_signature": False})
    now = datetime.now(timezone.utc)
    # wrong secret
    forged = jwt.encode(claims | {"role": "reception"}, "guessed-secret", algorithm="HS256")
    assert client.get("/api/admin/appointments", headers=H(forged)).status_code == 401
    # alg=none
    none_tok = jwt.encode(claims, None, algorithm="none")
    assert client.get("/api/auth/me", headers=H(none_tok)).status_code == 401
    # role changed but correctly signed (e.g. leaked secret) still has to match the DB role
    escalated = jwt.encode(claims | {"role": "reception"}, settings.jwt_secret, algorithm="HS256")
    assert client.get("/api/admin/appointments", headers=H(escalated)).status_code == 401
    # expired
    expired = jwt.encode(claims | {"exp": now - timedelta(minutes=1)}, settings.jwt_secret, algorithm="HS256")
    assert client.get("/api/auth/me", headers=H(expired)).status_code == 401
    # garbage / missing
    assert client.get("/api/auth/me", headers=H("abc.def.ghi")).status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_security_headers(client):
    r = client.get("/api/config")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Cache-Control"] == "no-store"


def test_signup_rate_limited_per_ip(client):
    codes = [signup(client).status_code for _ in range(11)]
    assert codes[:10] == [201] * 10 and codes[10] == 429
