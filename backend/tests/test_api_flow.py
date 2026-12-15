"""End-to-end API test of the judge scenarios (no AI involved).

Needs DATABASE_URL. WARNING: it presses "Reset demo data" on that database.
Run:  python -m pytest -q tests/test_api_flow.py
"""
import os

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL") and not os.path.exists(".env"),
                                reason="DATABASE_URL not configured")

from app.main import app  # noqa: E402

PW = "Demo123!"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def login(client, who: str) -> dict:
    r = client.post("/api/auth/login", json={"email": f"{who}@shifacare.example", "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_full_judge_flow(client):
    # every demo login works, wrong password does not
    for who in ["reception", "bilal", "usama", "rabia", "hira", "nadia", "kashif", "amna"]:
        login(client, who)
    assert client.post("/api/auth/login", json={"email": "bilal@shifacare.example", "password": "demo123!"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": " Bilal@ShifaCare.example ", "password": PW}).status_code == 200

    admin, bilal, hira = login(client, "reception"), login(client, "bilal"), login(client, "hira")
    assert client.post("/api/admin/reset", headers=admin).json()["ok"]

    cfg = client.get("/api/config").json()
    assert cfg["clinic_date_label"] == "Clinic date: Tue 15 Dec 2026"

    all_appts = client.get("/api/admin/appointments", headers=admin).json()["appointments"]
    assert sorted((a["patient_name"], a["doctor_name"], a["start"]) for a in all_appts) == [
        ("Bilal Hassan", "Dr. Nadia Rehman", "2026-12-17T11:00"),
        ("Rabia Anwar", "Dr. Amna Farooq", "2026-12-17T11:00"),
        ("Usama Tariq", "Dr. Kashif Mir", "2026-12-16T16:00"),
    ]
    assert client.get("/api/appointments/mine", headers=hira).json()["appointments"] == []

    # --- Test 1: reschedule with confirmation
    mine = client.get("/api/appointments/mine", headers=bilal).json()["appointments"]
    assert len(mine) == 1 and mine[0]["start"] == "2026-12-17T11:00"
    r = client.post("/api/proposals", headers=bilal, json={
        "action": "RESCHEDULE", "appointment_id": mine[0]["id"], "start": "2026-12-18T11:00"}).json()
    assert r["code"] == "PROPOSED", r
    assert "Thursday 17 December 2026 at 11:00" in r["message"] and "Friday 18 December 2026 at 11:00" in r["message"]
    pid = r["payload"]["proposal"]["id"]
    # nothing changed before confirm
    assert client.get("/api/appointments/mine", headers=bilal).json()["appointments"][0]["start"] == "2026-12-17T11:00"
    # another patient cannot confirm Bilal's proposal
    assert client.post(f"/api/proposals/{pid}/confirm", headers=hira).json()["code"] == "NOT_FOUND"
    c = client.post(f"/api/proposals/{pid}/confirm", headers=bilal).json()
    assert c["code"] == "CONFIRMED" and c["changed"], c
    mine = client.get("/api/appointments/mine", headers=bilal).json()["appointments"]
    assert mine[0]["start"] == "2026-12-18T11:00"
    assert any("Rescheduled from Thu 17 Dec 11:00" in h["text"] for h in mine[0]["history"])
    # confirming twice does nothing
    assert client.post(f"/api/proposals/{pid}/confirm", headers=bilal).json()["code"] == "NOT_PENDING"

    # --- Test 2: reception sees the change; old slot is free
    changes = client.get("/api/admin/changes", headers=admin).json()["changes"]
    assert changes[0]["action"] == "RESCHEDULED" and changes[0]["by_role"] == "patient"
    grid = client.get("/api/schedule?date=2026-12-17", headers=admin).json()["doctors"]
    nadia_thu = {s["time"]: s for s in grid[0]["slots"]}
    assert nadia_thu["11:00"]["status"] == "FREE"
    grid = client.get("/api/schedule?date=2026-12-18", headers=hira).json()["doctors"]
    assert {s["time"]: s for s in grid[0]["slots"]}["11:00"]["status"] == "BOOKED"
    assert "patient_name" not in {s["time"]: s for s in grid[0]["slots"]}["11:00"]  # privacy

    # --- Test 3: double booking blocked, alternatives offered
    r = client.post("/api/proposals", headers=hira, json={
        "action": "BOOK", "doctor_id": 1, "start": "2026-12-18T11:00"}).json()
    assert r["code"] == "TAKEN" and "already booked" in r["message"], r
    alts = r["payload"]["alternatives"]
    assert alts and all(a["start"] != "2026-12-18T11:00" for a in alts)
    assert client.get("/api/appointments/mine", headers=hira).json()["appointments"] == []
    # pick an alternative, then say no -> nothing booked
    r = client.post("/api/proposals", headers=hira, json={"action": "BOOK", "doctor_id": 1, "start": alts[0]["start"]}).json()
    assert r["code"] == "PROPOSED"
    assert client.post(f"/api/proposals/{r['payload']['proposal']['id']}/discard", headers=hira).json()["code"] == "DISCARDED"
    assert client.get("/api/appointments/mine", headers=hira).json()["appointments"] == []
    # pick again and confirm -> booked
    r = client.post("/api/proposals", headers=hira, json={"action": "BOOK", "doctor_id": 1, "start": alts[0]["start"]}).json()
    assert client.post(f"/api/proposals/{r['payload']['proposal']['id']}/confirm", headers=hira).json()["code"] == "CONFIRMED"
    assert len(client.get("/api/appointments/mine", headers=hira).json()["appointments"]) == 1

    # --- Test 4 edge cases
    r = client.post("/api/proposals", headers=hira, json={"action": "BOOK", "doctor_id": 1, "start": "2026-12-19T11:00"}).json()
    assert r["code"] == "CLINIC_CLOSED" and "Monday 21 December 2026" in r["message"], r
    r = client.post("/api/proposals", headers=hira, json={"action": "BOOK", "doctor_id": 2, "start": "2026-12-15T16:00"}).json()
    assert r["code"] == "DOCTOR_OFF", r
    alt_days = {a["start"][:10] for a in r["payload"]["alternatives"]}
    assert alt_days <= {"2026-12-16", "2026-12-18"} and alt_days, alt_days
    r = client.post("/api/proposals", headers=hira, json={"action": "BOOK", "doctor_id": 1, "start": "2026-12-18T13:00"}).json()
    assert r["code"] == "OUTSIDE_HOURS"

    # race: two patients propose the same free slot, both confirm -> only one wins
    usama, rabia = login(client, "usama"), login(client, "rabia")
    p1 = client.post("/api/proposals", headers=usama, json={"action": "BOOK", "doctor_id": 1, "start": "2026-12-21T10:00"}).json()
    p2 = client.post("/api/proposals", headers=rabia, json={"action": "BOOK", "doctor_id": 1, "start": "2026-12-21T10:00"}).json()
    assert p1["code"] == p2["code"] == "PROPOSED"
    c1 = client.post(f"/api/proposals/{p1['payload']['proposal']['id']}/confirm", headers=usama).json()
    c2 = client.post(f"/api/proposals/{p2['payload']['proposal']['id']}/confirm", headers=rabia).json()
    assert c1["code"] == "CONFIRMED" and c2["code"] == "TAKEN", (c1, c2)

    # roles: patients cannot use reception routes
    assert client.get("/api/admin/appointments", headers=bilal).status_code == 403
    assert client.post("/api/admin/reset", headers=bilal).status_code == 403
    assert client.get("/api/appointments/mine").status_code == 401

    # doctor screen
    doc = login(client, "nadia")
    assert all(a["doctor_id"] == 1 for a in client.get("/api/doctor/appointments", headers=doc).json()["appointments"])

    # reset restores exactly the seed
    client.post("/api/admin/reset", headers=admin)
    assert len(client.get("/api/admin/appointments", headers=admin).json()["appointments"]) == 3
    assert client.get("/api/appointments/mine", headers=hira).json()["appointments"] == []
