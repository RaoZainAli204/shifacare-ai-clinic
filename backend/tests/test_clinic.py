from datetime import date, datetime, time

from app.clinic import (
    SlotProblem,
    check_slot_rules,
    day_slots,
    find_doctor,
    resolve_date,
    resolve_time,
)

TODAY = date(2026, 12, 15)  # Tue


def test_relative_dates_from_challenge_pack():
    assert resolve_date("tomorrow", TODAY) == date(2026, 12, 16)
    assert resolve_date("kal", TODAY) == date(2026, 12, 16)
    assert resolve_date("day after tomorrow", TODAY) == date(2026, 12, 17)
    assert resolve_date("parson", TODAY) == date(2026, 12, 17)
    assert resolve_date("Friday", TODAY) == date(2026, 12, 18)
    assert resolve_date("jumma", TODAY) == date(2026, 12, 18)
    assert resolve_date("Saturday", TODAY) == date(2026, 12, 19)
    assert resolve_date("next Monday", TODAY) == date(2026, 12, 21)
    assert resolve_date("next Tuesday", TODAY) == date(2026, 12, 22)
    assert resolve_date("today", TODAY) == TODAY


def test_explicit_dates():
    assert resolve_date("2026-12-18", TODAY) == date(2026, 12, 18)
    assert resolve_date("18 December", TODAY) == date(2026, 12, 18)
    assert resolve_date("Dec 21st", TODAY) == date(2026, 12, 21)
    assert resolve_date("18/12", TODAY) == date(2026, 12, 18)
    assert resolve_date("5 Jan", TODAY) == date(2027, 1, 5)
    assert resolve_date("Friday 18 December 2026", TODAY) == date(2026, 12, 18)
    assert resolve_date("nonsense", TODAY) is None


def test_times():
    assert resolve_time("11:00") == time(11, 0)
    assert resolve_time("4") == time(16, 0)
    assert resolve_time("4pm") == time(16, 0)
    assert resolve_time("4:30 PM") == time(16, 30)
    assert resolve_time("16:00") == time(16, 0)
    assert resolve_time("11") == time(11, 0)
    assert resolve_time("saade 4") == time(16, 30)
    assert resolve_time("4 baje shaam") == time(16, 0)
    assert resolve_time("12:30") == time(12, 30)


def test_find_doctor():
    assert find_doctor("Dr. Nadia").slug == "nadia"
    assert find_doctor("dentist").slug == "kashif"
    assert find_doctor("for my child").slug == "amna"
    assert find_doctor("pediatrician").slug == "amna"
    assert find_doctor("2").slug == "kashif"
    assert find_doctor("someone") is None


def test_slot_rules():
    nadia, kashif, amna = find_doctor("nadia"), find_doctor("kashif"), find_doctor("amna")
    assert check_slot_rules(nadia, datetime(2026, 12, 18, 11, 0)) is None
    assert check_slot_rules(nadia, datetime(2026, 12, 18, 12, 30)) is None  # last slot
    assert check_slot_rules(nadia, datetime(2026, 12, 18, 13, 0))[0] == SlotProblem.OUTSIDE_HOURS
    assert check_slot_rules(nadia, datetime(2026, 12, 19, 11, 0))[0] == SlotProblem.CLINIC_CLOSED
    assert check_slot_rules(kashif, datetime(2026, 12, 15, 16, 0))[0] == SlotProblem.DOCTOR_OFF
    assert check_slot_rules(amna, datetime(2026, 12, 16, 11, 0))[0] == SlotProblem.DOCTOR_OFF
    assert check_slot_rules(nadia, datetime(2026, 12, 18, 11, 15))[0] == SlotProblem.NOT_ON_SLOT
    assert check_slot_rules(nadia, datetime(2026, 12, 14, 11, 0))[0] == SlotProblem.PAST


def test_day_slots():
    nadia = find_doctor("nadia")
    slots = day_slots(nadia, date(2026, 12, 18))
    assert [s.strftime("%H:%M") for s in slots] == ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30"]
    assert day_slots(nadia, date(2026, 12, 19)) == []
