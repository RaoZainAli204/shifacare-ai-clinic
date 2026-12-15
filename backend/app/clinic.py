"""Clinic rules: doctors, working hours, slots, plus date/time parsing and formatting.

Pure functions only (no database). This is the single source of truth for
the schedule; the AI never decides whether a slot is valid.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .config import clinic_now, clinic_today, settings

SLOT_MINUTES = 30
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
DAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


@dataclass(frozen=True)
class Doctor:
    id: int
    slug: str
    name: str
    short_name: str
    speciality: str
    working_days: tuple[int, ...]  # Python weekday(): Mon=0 .. Sun=6
    start: time
    end: time
    keywords: tuple[str, ...]

    def works_on(self, d: date) -> bool:
        return d.weekday() in self.working_days

    def slot_times(self) -> list[time]:
        slots = []
        cur = datetime.combine(date.min, self.start)
        end = datetime.combine(date.min, self.end)
        while cur + timedelta(minutes=SLOT_MINUTES) <= end:
            slots.append(cur.time())
            cur += timedelta(minutes=SLOT_MINUTES)
        return slots

    @property
    def speciality_short(self) -> str:
        """'Paediatrician (children)' -> 'Paediatrician' (for use inside brackets)."""
        return self.speciality.split(" (")[0]

    @property
    def last_slot(self) -> time:
        return self.slot_times()[-1]

    @property
    def days_label(self) -> str:
        days = list(self.working_days)
        if days == list(range(days[0], days[-1] + 1)) and len(days) > 2:
            return f"{DAY_SHORT[days[0]]} - {DAY_SHORT[days[-1]]}"
        return ", ".join(DAY_SHORT[d] for d in days)

    @property
    def hours_label(self) -> str:
        return f"{self.start:%H:%M} - {self.end:%H:%M}"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "slug": self.slug,
            "name": self.name,
            "short_name": self.short_name,
            "speciality": self.speciality,
            "working_days": [DAY_NAMES[d] for d in self.working_days],
            "days_label": self.days_label,
            "hours_label": self.hours_label,
            "start": f"{self.start:%H:%M}",
            "end": f"{self.end:%H:%M}",
            "last_slot": f"{self.last_slot:%H:%M}",
        }


DOCTORS: list[Doctor] = [
    Doctor(
        id=1, slug="nadia", name="Dr. Nadia Rehman", short_name="Dr. Nadia",
        speciality="General Physician", working_days=(0, 1, 2, 3, 4),
        start=time(10, 0), end=time(13, 0),
        keywords=("nadia", "rehman", "general physician", "physician", "gp", "general",
                  "family doctor", "fever", "flu", "checkup", "check-up"),
    ),
    Doctor(
        id=2, slug="kashif", name="Dr. Kashif Mir", short_name="Dr. Kashif",
        speciality="Dentist", working_days=(0, 2, 4),
        start=time(15, 0), end=time(18, 0),
        keywords=("kashif", "mir", "dentist", "dental", "teeth", "tooth", "daant", "dant",
                  "daanton", "danton"),
    ),
    Doctor(
        id=3, slug="amna", name="Dr. Amna Farooq", short_name="Dr. Amna",
        speciality="Paediatrician (children)", working_days=(1, 3),
        start=time(11, 0), end=time(14, 0),
        keywords=("amna", "farooq", "paediatrician", "pediatrician", "paediatric", "pediatric",
                  "child", "children", "kid", "kids", "baby", "son", "daughter", "bacha",
                  "bachay", "bachon", "bachi", "bache", "beta", "beti"),
    ),
]
DOCTORS_BY_ID = {d.id: d for d in DOCTORS}


def get_doctor(doctor_id: int) -> Doctor | None:
    return DOCTORS_BY_ID.get(int(doctor_id))


def find_doctor(text: str | int | None) -> Doctor | None:
    """Resolve 'Dr. Nadia', 'dentist', 'kashif', '2', 'child specialist' ... to a doctor."""
    if text is None:
        return None
    s = str(text).strip().lower()
    if not s:
        return None
    if s.isdigit():
        return DOCTORS_BY_ID.get(int(s))
    # Names first (strongest signal), then speciality keywords.
    for doc in DOCTORS:
        if doc.slug in s or doc.name.lower() in s:
            return doc
    for doc in DOCTORS:
        for kw in doc.keywords:
            if re.search(rf"\b{re.escape(kw)}\b", s):
                return doc
    return None


# ---------------------------------------------------------------- formatting

def fmt_date_full(d: date) -> str:
    """Friday 18 December 2026"""
    return f"{DAY_NAMES[d.weekday()]} {d.day} {d:%B} {d.year}"


def fmt_date_short(d: date) -> str:
    """Fri 18 Dec 2026"""
    return f"{DAY_SHORT[d.weekday()]} {d.day} {d:%b} {d.year}"


def fmt_dt_full(dt: datetime) -> str:
    """Friday 18 December 2026 at 11:00"""
    return f"{fmt_date_full(dt.date())} at {dt:%H:%M}"


def fmt_dt_short(dt: datetime) -> str:
    """Fri 18 Dec 11:00"""
    return f"{DAY_SHORT[dt.weekday()]} {dt.day} {dt:%b} {dt:%H:%M}"


def fmt_day_month(d: date) -> str:
    """Friday 18 December (used in progress messages)"""
    return f"{DAY_NAMES[d.weekday()]} {d.day} {d:%B}"


# ------------------------------------------------------------ date parsing

WEEKDAY_WORDS: dict[str, int] = {
    "monday": 0, "mon": 0, "pir": 0, "peer": 0, "somwar": 0, "somvar": 0,
    "tuesday": 1, "tue": 1, "tues": 1, "mangal": 1, "mangalwar": 1,
    "wednesday": 2, "wed": 2, "budh": 2, "budhwar": 2, "bud": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3, "jumeraat": 3, "jumerat": 3,
    "jumairat": 3, "jumarat": 3,
    "friday": 4, "fri": 4, "juma": 4, "jumma": 4, "jummah": 4, "jumah": 4, "jumuah": 4,
    "saturday": 5, "sat": 5, "hafta": 5, "hafte": 5, "haftay": 5, "sanichar": 5,
    "sunday": 6, "sun": 6, "itwar": 6, "itwaar": 6, "etwar": 6, "itvar": 6,
}
MONTH_WORDS: dict[str, int] = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4,
    "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11,
    "november": 11, "dec": 12, "december": 12,
}


def next_weekday(weekday: int, today: date | None = None) -> date:
    """First date strictly after today that falls on `weekday`.

    With today = Tue 15 Dec 2026: Friday -> 18 Dec, Monday -> 21 Dec, Tuesday -> 22 Dec.
    """
    today = today or clinic_today()
    delta = (weekday - today.weekday() - 1) % 7 + 1
    return today + timedelta(days=delta)


def _roll_year(d: date, today: date) -> date:
    return d if d >= today else d.replace(year=d.year + 1)


def resolve_date(expr: str | None, today: date | None = None) -> date | None:
    """Turn 'Friday', 'kal', 'day after tomorrow', '2026-12-18', '18 Dec', '18/12' into a date."""
    if not expr:
        return None
    today = today or clinic_today()
    s = str(expr).strip().lower()

    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", s)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None

    tokens = re.findall(r"[a-z]+|\d+", s)

    # "18 December", "December 18th", "18th dec 2026"
    month = next((MONTH_WORDS[t] for t in tokens if t in MONTH_WORDS), None)
    if month:
        nums = [int(t) for t in tokens if t.isdigit()]
        day = next((n for n in nums if 1 <= n <= 31), None)
        year = next((n for n in nums if n >= 2000), None)
        if day:
            try:
                d = date(year or today.year, month, day)
                return d if year else _roll_year(d, today)
            except ValueError:
                return None

    # "18/12", "18-12-2026", "18.12"  (day first, as written in Pakistan)
    m = re.search(r"\b(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{2,4}))?\b", s)
    if m:
        dd, mm = int(m.group(1)), int(m.group(2))
        yy = int(m.group(3)) if m.group(3) else None
        if yy is not None and yy < 100:
            yy += 2000
        try:
            d = date(yy or today.year, mm, dd)
            return d if yy else _roll_year(d, today)
        except ValueError:
            return None

    if "day after tomorrow" in s or any(t in ("parson", "parso", "parsoon", "parsun", "parsu") for t in tokens):
        return today + timedelta(days=2)
    if any(t in ("tomorrow", "tmrw", "tmr", "tomorow", "tommorow", "kal", "kul") for t in tokens):
        return today + timedelta(days=1)
    if any(t in ("today", "aaj", "aj", "tonight") for t in tokens):
        return today

    for t in tokens:
        if t in WEEKDAY_WORDS:
            return next_weekday(WEEKDAY_WORDS[t], today)

    # bare "18th" -> 18th of this month (or next month if already past)
    m = re.fullmatch(r"(\d{1,2})(st|nd|rd|th)?", s)
    if m:
        dd = int(m.group(1))
        try:
            d = date(today.year, today.month, dd)
        except ValueError:
            return None
        if d < today:
            nm = today.month % 12 + 1
            ny = today.year + (1 if today.month == 12 else 0)
            try:
                d = date(ny, nm, dd)
            except ValueError:
                return None
        return d
    return None


def resolve_time(expr: str | None) -> time | None:
    """Turn '11:00', '4', '4pm', '4:30 pm', '16:00', 'saade 4', '4 baje shaam' into a time.

    A bare hour from 1 to 7 is read as afternoon (clinic hours are 10:00 - 18:00).
    """
    if expr is None:
        return None
    s = str(expr).strip().lower()
    if not s:
        return None
    m = re.search(r"(\d{1,2})(?:\s*[:.]\s*(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?", s)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2)) if m.group(2) else 0
    ampm = (m.group(3) or "").replace(".", "")
    if not m.group(2) and re.search(r"\b(saade|sade|saadhe|sadhe|half past)\b", s):
        minute = 30
    if ampm == "pm" or re.search(r"\b(shaam|sham|evening|afternoon|dopahar|dopehar)\b", s):
        if hour < 12:
            hour += 12
    elif ampm == "am" or re.search(r"\b(subah|morning)\b", s):
        if hour == 12:
            hour = 0
    elif 1 <= hour <= 7:
        hour += 12
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


# ------------------------------------------------------------- slot rules

class SlotProblem:
    PAST = "PAST"
    CLINIC_CLOSED = "CLINIC_CLOSED"
    DOCTOR_OFF = "DOCTOR_OFF"
    OUTSIDE_HOURS = "OUTSIDE_HOURS"
    NOT_ON_SLOT = "NOT_ON_SLOT"
    TOO_FAR = "TOO_FAR"
    TAKEN = "TAKEN"
    PATIENT_BUSY = "PATIENT_BUSY"
    SAME_SLOT = "SAME_SLOT"


def check_slot_rules(doctor: Doctor, start: datetime) -> tuple[str, str] | None:
    """Return (code, explanation) if `start` breaks a clinic rule, else None.

    Does not check whether the slot is already booked (that needs the database).
    """
    d = start.date()
    if start <= clinic_now():
        return SlotProblem.PAST, (
            f"{fmt_dt_full(start)} is in the past (clinic date is {fmt_date_full(clinic_today())}, "
            f"{clinic_now():%H:%M})."
        )
    if d > clinic_today() + timedelta(days=settings.booking_horizon_days):
        return SlotProblem.TOO_FAR, (
            f"Bookings can only be made up to {settings.booking_horizon_days} days ahead."
        )
    if d.weekday() >= 5:
        return SlotProblem.CLINIC_CLOSED, (
            f"The clinic is closed on Saturdays and Sundays, and {fmt_date_full(d)} is a {DAY_NAMES[d.weekday()]}."
        )
    if not doctor.works_on(d):
        return SlotProblem.DOCTOR_OFF, (
            f"{doctor.name} ({doctor.speciality_short}) does not work on {DAY_NAMES[d.weekday()]}s. "
            f"{doctor.short_name} works {doctor.days_label}, {doctor.hours_label}."
        )
    t = start.time()
    if t < doctor.start or t > doctor.last_slot:
        return SlotProblem.OUTSIDE_HOURS, (
            f"{t:%H:%M} is outside {doctor.short_name}'s hours. {doctor.name} sees patients "
            f"{doctor.hours_label} ({doctor.days_label}); the last appointment starts at {doctor.last_slot:%H:%M}."
        )
    if t.minute not in (0, 30) or t.second or t.microsecond:
        return SlotProblem.NOT_ON_SLOT, (
            "Appointments are 30 minutes long and start on the hour or half hour (e.g. 11:00 or 11:30)."
        )
    return None


def day_slots(doctor: Doctor, d: date) -> list[datetime]:
    """All bookable slot start times for a doctor on a date (ignores existing bookings)."""
    if d.weekday() >= 5 or not doctor.works_on(d):
        return []
    now = clinic_now()
    return [dt for dt in (datetime.combine(d, t) for t in doctor.slot_times()) if dt > now]


def calendar_lines(days: int = 14, today: date | None = None, compact: bool = False) -> list[str]:
    """Human/AI readable calendar used in the system prompt."""
    today = today or clinic_today()
    lines = []
    for i in range(days):
        d = today + timedelta(days=i)
        tags = []
        if i == 0:
            tags.append("today / aaj")
        elif i == 1:
            tags.append("tomorrow / kal")
        elif i == 2:
            tags.append("day after tomorrow / parson")
        if d == next_weekday(d.weekday(), today):
            tags.append(f'"{DAY_NAMES[d.weekday()]}" / "next {DAY_NAMES[d.weekday()]}"')
        if d.weekday() >= 5 and not compact:
            tags.append("CLINIC CLOSED")
        open_docs = [doc.short_name for doc in DOCTORS if doc.works_on(d) and d.weekday() < 5]
        extra = f" — doctors working: {', '.join(open_docs)}" if open_docs and not compact else ""
        tag_text = f" ({'; '.join(tags)})" if tags else ""
        lines.append(f"- {d.isoformat()} = {fmt_date_full(d)}{tag_text}{extra}")
    return lines
