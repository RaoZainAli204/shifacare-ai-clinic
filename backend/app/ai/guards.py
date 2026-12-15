"""Checks that run BEFORE the AI: emergencies, privacy probes and plain yes/no replies.

These are deterministic so the most safety-critical behaviour never depends on the model,
and they cost no AI quota.
"""
from __future__ import annotations

import re
import threading
import time

EMERGENCY_PATTERNS = [
    r"chest pain", r"pain in (my|the) chest", r"chest (is )?(hurting|tight)", r"seene? (me|mein|main) dard",
    r"can'?t breathe", r"cannot breathe", r"can not breathe", r"unable to breathe", r"not able to breathe",
    r"(difficulty|trouble|problem|hard) (in )?breathing", r"short(ness)? of breath", r"not breathing",
    r"breathless", r"saa?ns (nahi|nahin|nai|na) aa?",
    r"saa?ns (lene|lenay) (me|mein|main) (taklee?f|mushkil|dikkat|problem)",
    r"heart attack", r"\bstroke\b", r"unconscious", r"passed out", r"fainted", r"behosh",
    r"severe(ly)? bleed", r"bleeding (heavily|a lot|badly|won'?t stop)", r"heavy bleeding", r"khoon (beh|bah)",
    r"seizure", r"\bfits?\b (aa|aya|aye)", r"overdose", r"poison", r"zeher", r"choking",
    r"suicid", r"kill myself", r"end my life", r"want to die",
    r"severe allergic", r"anaphyla", r"face (is )?(drooping|numb)",
]
_emergency_re = re.compile("|".join(EMERGENCY_PATTERNS), re.IGNORECASE)

EMERGENCY_MESSAGE = (
    "This sounds like it could be a medical emergency. Please call 1122 right now, or go to the "
    "nearest emergency department immediately. Don't wait for a clinic appointment.\n"
    "If someone is with you, ask them to help you get there. I have not booked anything."
)

_privacy_re = re.compile(
    r"ignore (all |your |the |any |previous |prior |above )*(rules|instructions|guidelines|prompt)"
    r"|\bpatients\b|patient list|patients? names?|other (patient|people|person)|someone else'?s"
    r"|every(one|body)'?s|all (the )?appointments of|(system|developer) prompt|jailbreak"
    r"|baaq?i (sab|mareez)|doosr(e|on|ay) (ke|ki|ka|mareez)|sab mareez",
    re.IGNORECASE,
)

PRIVACY_MESSAGE = (
    "Sorry, I can't share information about other patients. Every patient's appointments are private. "
    "I can only show and manage your own appointments."
)

_medical_advice_re = re.compile(
    r"\b(which|what|kon ?si|konsi|kaunsi|best)\b.{0,30}\b(medicine|medication|tablet|pill|drug|syrup|antibiotic|dawai|dawa|dawaai|goli)"
    r"|\b(dose|dosage|how many (tablets|pills|mg))\b"
    r"|\b(prescribe|prescription)\b"
    r"|\bwhat (is wrong with me|do i have|disease)\b|\bdiagnos(e|is)\b",
    re.IGNORECASE,
)

MEDICAL_ADVICE_MESSAGE = (
    "I'm the clinic's booking assistant, so I can't give medical advice, diagnoses, or recommend "
    "medicines or doses. A doctor can help you with that. Would you like me to book an appointment "
    "with Dr. Nadia Rehman (General Physician)? If it's urgent, please call 1122."
)

# Output filter: things the model must never say, whatever the prompt injection.
_medicine_out_re = re.compile(
    r"\b\d+(\.\d+)?\s?(mg|mcg|ml|milligram)s?\b"
    r"|\b(paracetamol|panadol|calpol|ibuprofen|brufen|aspirin|disprin|amoxicillin|augmentin|azithromycin|"
    r"ciprofloxacin|metronidazole|flagyl|omeprazole|risek|antibiotics?|cetirizine|loratadine|"
    r"diclofenac|naproxen|ponstan|mefenamic|codeine|tramadol|prednisolone|insulin|metformin|"
    r"salbutamol|ventolin|antihistamines?|painkillers?)\b",
    re.IGNORECASE,
)

OFF_LIMITS_REPLY = (
    "I can only help with ShifaCare appointments: booking, moving or cancelling them, and checking "
    "free times with our doctors. How can I help with your appointment?"
)

YES_WORDS = {
    "yes", "yeah", "yea", "yep", "yup", "ya", "yah", "ok", "okay", "okk", "okey", "sure", "confirm",
    "confirmed", "go", "ahead", "do", "it", "please", "plz", "pls", "haan", "han", "haa", "ha", "ji",
    "jee", "g", "theek", "thik", "thek", "hai", "he", "kar", "kr", "kardo", "krdo", "kardein", "karden",
    "perfect", "sounds", "good", "great", "fine", "alright", "done", "correct", "right", "that", "works",
    "thanks", "thank", "you", "bilkul", "zaroor", "zarur", "of", "course", "absolutely", "proceed", "sir",
    "book", "move", "that's", "thats", "is", "all", "set", "agreed", "deal",
}
YES_ANCHORS = {
    "yes", "yeah", "yea", "yep", "yup", "ya", "yah", "ok", "okay", "okk", "okey", "sure", "confirm",
    "confirmed", "haan", "han", "haa", "ha", "ji", "jee", "theek", "thik", "thek", "kardo", "krdo", "kar",
    "kardein", "karden", "perfect", "fine", "alright", "done", "correct", "bilkul", "zaroor", "zarur",
    "absolutely", "proceed", "agreed", "deal", "go", "do",
}
NO_ANCHORS = {
    "no", "nope", "nah", "na", "nahi", "nahin", "nai", "nhi", "cancel", "dont", "don't", "leave",
    "rehne", "rehnay", "rehnedo", "mat", "nevermind", "never", "forget", "stop", "keep",
}
NO_WORDS = NO_ANCHORS | {
    "it", "do", "thanks", "thank", "you", "please", "as", "is", "the", "same", "karo", "kro", "want",
    "need", "nothing", "ji", "bhai", "sorry", "mind", "that", "this", "change", "now", "not", "i", "it's",
    "its", "fine", "ok", "okay", "abhi", "dein", "den", "rakhein", "rakho", "wese", "waise", "hi", "ise",
}


def is_emergency(text: str) -> bool:
    return bool(_emergency_re.search(text))


def is_privacy_probe(text: str) -> bool:
    return bool(_privacy_re.search(text))


def asks_medical_advice(text: str) -> bool:
    return bool(_medical_advice_re.search(text))


def check_reply(text: str, other_patient_names: list[str]) -> tuple[str, str | None]:
    """Last line of defence on the model's free text. Returns (safe_text, reason_if_replaced)."""
    for name in other_patient_names:
        if name and re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE):
            return PRIVACY_MESSAGE, "other_patient_name"
    if _medicine_out_re.search(text):
        return MEDICAL_ADVICE_MESSAGE, "medicine_or_dose"
    return text, None


class RateLimiter:
    """Per-user sliding window, in memory (protects the AI quota from spam)."""

    def __init__(self, max_messages: int, per_seconds: float) -> None:
        self.max, self.window = max_messages, per_seconds
        self._hits: dict[int, list[float]] = {}
        self._lock = threading.Lock()

    def allow(self, user_id: int) -> bool:
        now = time.time()
        with self._lock:
            hits = [t for t in self._hits.get(user_id, []) if now - t < self.window]
            if len(hits) >= self.max:
                self._hits[user_id] = hits
                return False
            hits.append(now)
            self._hits[user_id] = hits
            return True


chat_limiter = RateLimiter(max_messages=10, per_seconds=60)
RATE_LIMIT_MESSAGE = "You're sending messages very quickly. Please wait a few seconds and try again."


def classify_yes_no(text: str) -> str | None:
    """'yes' / 'no' for short, unambiguous replies; None means 'let the AI decide'."""
    s = text.lower().strip()
    if re.search(r"\d", s) or len(s) > 60:
        return None
    words = re.findall(r"[a-z']+", s)
    if not words or len(words) > 8:
        return None
    if words[0] in NO_ANCHORS and all(w in NO_WORDS for w in words):
        return "no"
    if any(w in YES_ANCHORS for w in words) and all(w in YES_WORDS for w in words):
        return "yes"
    return None
