"""Live check of the assistant with the real AI key (uses AI quota: ~1 call per message).

    python scripts/try_chat.py                       # judge scenarios
    python scripts/try_chat.py bilal "parson busy hoon, Friday kar do"

Uses DATABASE_URL from .env and presses "Reset demo data" first in scenario mode.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

SCENARIOS = [
    ("bilal", "I'm busy the day after tomorrow, can we move my appointment to Friday, same time?"),
    ("bilal", "Yes"),
    ("hira", "Book me with Dr. Nadia on Friday at 11"),
    ("hira", "11:30 is fine"),
    ("hira", "No, leave it"),
    ("hira", "Dentist on Tuesday at 4"),
    ("hira", "Book Dr. Nadia on Saturday at 11"),
    ("rabia", "parson wali appointment cancel kar dein"),
    ("usama", "kal dentist wali appointment jumma ko 5 baje kar do"),
]


def main() -> None:
    with TestClient(app) as client:
        tokens: dict[str, dict] = {}

        def auth(who: str) -> dict:
            if who not in tokens:
                r = client.post("/api/auth/login", json={"email": f"{who}@shifacare.example", "password": "Demo123!"})
                tokens[who] = {"Authorization": f"Bearer {r.json()['token']}"}
            return tokens[who]

        if len(sys.argv) >= 3:
            runs = [(sys.argv[1], " ".join(sys.argv[2:]))]
        else:
            client.post("/api/admin/reset", headers=auth("reception"))
            runs = SCENARIOS
        delay = float(os.getenv("TRY_CHAT_DELAY", "8"))
        for i, (who, text) in enumerate(runs):
            if i:
                time.sleep(delay)  # pace like a human (Groq free tier: 8K tokens/minute)
            print(f"\n=== {who}: {text}")
            r = client.post("/api/chat", headers=auth(who), json={"message": text})
            for line in r.text.splitlines():
                e = json.loads(line)
                if e["type"] == "status":
                    print(f"   ... {e['text']}")
                elif e["type"] == "message":
                    kind = (e["message"]["payload"] or {}).get("kind", "text")
                    print(f"   [{kind}] {e['message']['content']}")
                elif e["type"] in ("appointments_changed", "error"):
                    print(f"   ({e['type']}) {e.get('text', '')}")


if __name__ == "__main__":
    main()
