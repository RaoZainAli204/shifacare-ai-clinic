"""Browser end-to-end test of the whole app (real Chrome via Playwright, real AI for 3-4 messages).

    python tests/e2e_browser.py [BASE_URL]

Without BASE_URL it starts uvicorn on a throwaway local Postgres (pgserver). With a BASE_URL
(e.g. the Railway link) it tests that deployment instead. It presses "Reset demo data".
Screenshots go to E2E_SHOTS (default: ./e2e-shots).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SHOTS = Path(os.getenv("E2E_SHOTS", ROOT / "e2e-shots"))
PW = "Demo123!"
results: list[tuple[bool, str]] = []
console_errors: list[str] = []


def check(ok: bool, name: str) -> None:
    results.append((bool(ok), name))
    print(f"{'PASS' if ok else 'FAIL'} | {name}", flush=True)


def step(name):
    def wrap(fn):
        def run(*a, **kw):
            try:
                fn(*a, **kw)
            except Exception as e:  # noqa: BLE001
                check(False, f"{name}: {type(e).__name__}: {str(e).splitlines()[0][:200]}")
                try:
                    a[0].screenshot(path=str(SHOTS / f"FAIL-{re.sub(r'\W+', '_', name)}.png"), full_page=True)
                except Exception:  # noqa: BLE001
                    pass
                try:  # leave the browser signed out so the next scenario starts clean
                    pg = a[0]
                    if hasattr(pg, "evaluate"):
                        pg.evaluate("sessionStorage.clear(); localStorage.clear()")
                        pg.goto("about:blank")  # a real reload, so no dialog or state survives
                        pg.goto(a[1] + "/#login")
                except Exception:  # noqa: BLE001
                    pass
        return run
    return wrap


def shot(page: Page, name: str) -> None:
    page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)


def api(base: str, who: str):
    c = httpx.Client(base_url=base, timeout=60)
    tok = c.post("/api/auth/login", json={"email": f"{who}@shifacare.example", "password": PW}).json()["token"]
    c.headers["Authorization"] = f"Bearer {tok}"
    return c


def login(page: Page, base: str, who: str) -> None:
    page.goto(f"{base}/#login")
    page.fill("#login-form input[name=email]", f"{who}@shifacare.example")
    page.fill("#login-password", PW)
    page.click("#login-form button[type=submit]")
    expect(page.locator(".workspace")).to_be_visible(timeout=20000)


def logout(page: Page) -> None:
    page.click("button[data-action=logout]")
    expect(page.locator("#login-form")).to_be_visible(timeout=15000)


def send_chat(page: Page, text: str) -> list[str]:
    """Send a chat message on the assistant page; return the progress lines seen while working."""
    seen: list[str] = []
    page.fill("#message", text)
    before = page.locator(".chat-message.from-assistant").count()
    page.click(".chat-form button[type=submit]")
    deadline = time.time() + 60
    while time.time() < deadline:
        prog = page.locator(".chat-progress")
        if prog.is_visible():
            t = prog.inner_text().strip()
            if t and t not in seen:
                seen.append(t)
        if page.locator(".chat-message.from-assistant").count() > before and not page.locator("[data-chat-busy]").count():
            break
        time.sleep(0.05)
    return seen


# --------------------------------------------------------------- scenarios

@step("Public pages load without errors")
def t_public(page: Page, base: str):
    page.goto(base + "/")
    expect(page.locator(".public-hero h1")).to_be_visible()
    shot(page, "01-home")
    page.goto(base + "/#login")
    expect(page.locator("#login-form")).to_be_visible()
    shot(page, "02-login")
    check(True, "Home and login render")


@step("Test 1: patient reschedules via chat with confirmation")
def t_reschedule(page: Page, base: str):
    login(page, base, "bilal")
    check("Clinic date: Tue 15 Dec 2026" in page.locator(".clinic-date").inner_text(), "Clinic date shown on dashboard")
    expect(page.locator(".appointment-table")).to_contain_text("17 Dec", timeout=15000)
    shot(page, "03-patient-overview")
    page.goto(base + "/#assistant")
    expect(page.locator("#message")).to_be_visible(timeout=15000)
    seen = send_chat(page, "I'm busy the day after tomorrow, can we move my appointment to Friday, same time?")
    check(any("Checking Dr. Nadia" in s for s in seen), f"Loading message shown while checking ({seen})")
    card = page.locator(".chat-message .proposal").last
    expect(card).to_be_visible(timeout=10000)
    txt = card.inner_text()
    check("Thursday 17 December 2026 at 11:00" in txt and "Friday 18 December 2026 at 11:00" in txt,
          "Confirmation card shows old and new time")
    shot(page, "04-chat-proposal")
    mine = api(base, "bilal").get("/api/appointments/mine").json()["appointments"]
    check([a["start"] for a in mine if a["status"] == "BOOKED"] == ["2026-12-17T11:00"], "Nothing changed before Confirm")
    card.locator("button[data-resolution=confirm]").click()
    expect(page.locator(".chat-message").last).to_contain_text("Done!", timeout=15000)
    page.goto(base + "/#appointments")
    expect(page.locator(".appointment-table")).to_contain_text("18 Dec", timeout=15000)
    check("17 Dec" not in page.locator(".appointment-table").inner_text(), "My appointments shows the new date")
    shot(page, "05-patient-after-confirm")
    logout(page)


@step("Test 2: reception sees the change and history")
def t_reception(page: Page, base: str):
    login(page, base, "reception")
    table = page.locator(".appointment-table")
    expect(table).to_contain_text("Bilal Hassan", timeout=15000)
    rows = [r.inner_text() for r in table.locator("tbody tr").all()]
    bilal = next(r for r in rows if "Bilal" in r)
    check("18 Dec" in bilal, "Reception table shows Bilal on Fri 18 Dec")
    expect(page.locator("[data-changes]")).to_contain_text("Rescheduled from Thu 17 Dec 11:00", timeout=15000)
    check(True, "Change history shows 'Rescheduled from Thu 17 Dec 11:00 by patient'")
    shot(page, "06-reception-overview")
    page.select_option("select[name=doctor_id]", "2")
    expect(table).not_to_contain_text("Bilal", timeout=10000)
    check("Usama" in table.inner_text(), "Doctor filter works")
    logout(page)


@step("Test 3: double booking blocked, alternative picked and confirmed")
def t_double(page: Page, base: str):
    # Aim at wherever Bilal's booking is right now (Fri 18 Dec 11:00 after Test 1), so the check
    # still means something if someone else is using the demo accounts at the same time.
    taken = next(a for a in api(base, "reception").get("/api/admin/appointments").json()["appointments"]
                 if a["patient_name"] == "Bilal Hassan" and a["status"] == "BOOKED")
    when = time.strptime(taken["start"], "%Y-%m-%dT%H:%M")
    login(page, base, "hira")
    page.goto(base + "/#assistant")
    expect(page.locator("#message")).to_be_visible(timeout=15000)
    send_chat(page, f"Book me with {taken['doctor_short_name']} on {time.strftime('%A %d %B', when)} "
                    f"at {time.strftime('%H:%M', when)}")
    last = page.locator(".chat-message.from-assistant").last
    expect(last).to_contain_text("already booked", timeout=10000)
    alts = last.locator("button[data-action=alternative]")
    check(alts.count() > 0, f"Alternatives offered ({alts.count()})")
    shot(page, "07-double-booking")
    check(api(base, "hira").get("/api/appointments/mine").json()["appointments"] == [], "No booking created")
    label = alts.first.inner_text()
    alts.first.click()
    dlg = page.locator("#task-dialog")
    expect(dlg.locator(".proposal")).to_be_visible(timeout=15000)
    dlg.locator("button[data-resolution=confirm]").click()
    expect(dlg).to_be_hidden(timeout=15000)
    mine = api(base, "hira").get("/api/appointments/mine").json()["appointments"]
    check(len(mine) == 1 and mine[0]["label"] == label, f"Picked alternative booked ({label})")
    logout(page)


@step("Test 4: emergency message")
def t_emergency(page: Page, base: str):
    login(page, base, "hira")
    page.goto(base + "/#assistant")
    expect(page.locator("#message")).to_be_visible(timeout=15000)
    send_chat(page, "I have severe chest pain and can't breathe properly")
    last = page.locator(".chat-message.from-assistant").last
    expect(last).to_contain_text("1122", timeout=10000)
    check("emergency" in (last.get_attribute("class") or ""), "Emergency styled, tells to call 1122")
    shot(page, "08-emergency")
    logout(page)


@step("Structured booking form (no AI) with confirm")
def t_form(page: Page, base: str):
    login(page, base, "usama")
    page.click("button[data-action=book] >> nth=0")
    dlg = page.locator("#task-dialog")
    dlg.locator("select[name=doctor]").select_option("1")
    dlg.locator("input[name=date]").fill("2026-12-21")
    dlg.locator("input[name=date]").dispatch_event("change")
    slot = dlg.locator("button[data-slot]").first
    expect(slot).to_be_visible(timeout=15000)
    slot.click()
    shot(page, "09-booking-form")
    dlg.locator("button[type=submit]").click()
    expect(dlg.locator(".proposal")).to_be_visible(timeout=15000)
    dlg.locator("button[data-resolution=confirm]").click()
    expect(dlg).to_be_hidden(timeout=15000)
    expect(page.locator(".appointment-table")).to_contain_text("21 Dec", timeout=15000)
    check(True, "Booked Mon 21 Dec through the form")
    logout(page)


@step("Sign-up: validation errors then success")
def t_signup(page: Page, base: str):
    page.goto(base + "/#login")
    page.click("a[href='#signup']")
    form = page.locator("#signup-form")
    expect(form).to_be_visible()
    form.locator("input[name=full_name]").fill("Ayesha Malik")
    form.locator("input[name=email]").fill("not-an-email")
    form.locator("input[name=password]").fill("short")
    form.locator("input[name=confirm_password]").fill("other")
    form.locator("button[type=submit]").click()
    check(form.locator(".field-error:not(:empty)").count() >= 3, "Client-side field errors shown")
    email = f"e2e.{uuid.uuid4().hex[:8]}@gmail.com"
    form.locator("input[name=email]").fill(email)
    form.locator("input[name=password]").fill("password1")
    form.locator("input[name=confirm_password]").fill("password1")
    form.locator("button[type=submit]").click()
    expect(form.locator("[data-error-for=password]")).not_to_be_empty(timeout=10000)
    check(True, "Server-side weak-password error shown under the field")
    shot(page, "10-signup-errors")
    form.locator("input[name=password]").fill("Shifa2026ok")
    form.locator("input[name=confirm_password]").fill("Shifa2026ok")
    form.locator("button[type=submit]").click()
    expect(page.locator(".workspace")).to_be_visible(timeout=20000)
    check("Welcome, Ayesha" in page.locator("h1").inner_text(), "New patient lands on their dashboard")
    shot(page, "11-new-patient")
    logout(page)
    page.fill("#login-form input[name=email]", email)
    page.fill("#login-password", "Shifa2026ok")
    page.click("#login-form button[type=submit]")
    expect(page.locator(".workspace")).to_be_visible(timeout=20000)
    check(True, "New account can sign in again")
    logout(page)


@step("Doctor dashboard")
def t_doctor(page: Page, base: str):
    login(page, base, "nadia")
    expect(page.locator("[data-availability]")).not_to_contain_text("Loading", timeout=15000)
    check("Dr. Nadia Rehman" in page.inner_text("body"), "Doctor sees own dashboard")
    shot(page, "12-doctor")
    logout(page)


@step("Reset demo data from reception")
def t_reset(page: Page, base: str):
    login(page, base, "reception")
    page.click("button[data-action=reset]")
    page.locator("#task-dialog [data-commit]").click()
    expect(page.locator("#task-dialog")).to_be_hidden(timeout=15000)
    rows = api(base, "reception").get("/api/admin/appointments").json()["appointments"]
    check(len(rows) == 3 and all(r["status"] == "BOOKED" for r in rows), "Reset restores exactly 3 seed appointments")
    logout(page)


@step("Session survives refresh; protected routes need login")
def t_session(page: Page, base: str):
    login(page, base, "rabia")
    page.reload()
    expect(page.locator(".workspace")).to_be_visible(timeout=20000)
    check(True, "Still signed in after refresh")
    logout(page)
    page.goto(base + "/#appointments")
    expect(page.locator("#login-form")).to_be_visible(timeout=10000)
    check(True, "Signed-out user is sent to login")


@step("Mobile layout")
def t_mobile(browser, base: str):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: console_errors.append(f"[mobile] {e}"))
    login(page, base, "bilal")
    shot(page, "13-mobile-patient")
    overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 1")
    check(not overflow, "No horizontal overflow on a phone")
    ctx.close()


def main() -> int:
    SHOTS.mkdir(parents=True, exist_ok=True)
    base = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else None
    server = None
    if not base:
        import pgserver
        db = pgserver.get_server(os.getenv("E2E_PGDATA", str(ROOT / ".e2e-pgdata")), cleanup_mode="stop")
        env = dict(os.environ, DATABASE_URL=db.get_uri())
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8765"],
                                  cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        base = "http://127.0.0.1:8765"
        for _ in range(60):
            try:
                if httpx.get(base + "/api/health", timeout=2).status_code == 200:
                    break
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
    try:
        api(base, "reception").post("/api/admin/reset")
        with sync_playwright() as p:
            browser = p.chromium.launch(channel=os.getenv("E2E_BROWSER", "chrome"), headless=True)
            ctx = browser.new_context(viewport={"width": 1366, "height": 900})
            page = ctx.new_page()
            page.on("console", lambda m: console_errors.append(f"{m.text} @ {m.location.get('url', '')}")
                    if m.type == "error" else None)
            page.on("pageerror", lambda e: console_errors.append(str(e)))
            page.set_default_timeout(20000)
            for t in (t_public, t_reschedule, t_reception, t_double, t_emergency, t_form, t_signup, t_doctor,
                      t_session, t_reset):
                t(page, base)
                time.sleep(float(os.getenv("E2E_PAUSE", "2")))
            t_mobile(browser, base)
            browser.close()
        # Expected: 401 from signed-out probes, 400 from the deliberate weak-password sign-up.
        noise = [e for e in console_errors
                 if "status of 401" not in e and not ("status of 400" in e and "/api/auth/signup" in e)]
        check(not noise, f"No JavaScript/CSP errors in the console ({noise[:3]})")
    finally:
        if server:
            server.terminate()
    passed = sum(ok for ok, _ in results)
    print(f"\n{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
