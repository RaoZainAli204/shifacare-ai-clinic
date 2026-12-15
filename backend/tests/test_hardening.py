from types import SimpleNamespace

import httpx
import openai

from app.ai import guards, llm as llm_mod
from app.ai.llm import LLMClient, parse_retry_after


def test_medical_advice_input_guard():
    assert guards.asks_medical_advice("which medicine should I take for fever?")
    assert guards.asks_medical_advice("bukhar ke liye konsi dawai lun")
    assert guards.asks_medical_advice("what dose of panadol for my son")
    assert not guards.asks_medical_advice("book me with Dr Nadia for my fever on Friday")


def test_output_guard():
    others = ["Bilal Hassan", "Bilal", "Hassan"]
    assert guards.check_reply("Bilal has the 11:00 slot", others)[1] == "other_patient_name"
    assert guards.check_reply("Take 500 mg paracetamol", [])[1] == "medicine_or_dose"
    assert guards.check_reply("Try some painkillers", [])[1] == "medicine_or_dose"
    ok = "Your appointment is on Friday 18 December 2026 at 11:00."
    assert guards.check_reply(ok, others) == (ok, None)


def test_rate_limiter():
    rl = guards.RateLimiter(3, 60)
    assert [rl.allow(1) for _ in range(4)] == [True, True, True, False]
    assert rl.allow(2)


def test_parse_retry_after():
    assert parse_retry_after("Please try again in 3.87s. Need more") == 3.87
    assert parse_retry_after("Please try again in 7m12.5s.") == 432.5
    assert parse_retry_after("try again in 1h2m3s") == 3723
    assert parse_retry_after("no hint") is None


def _rate_limit(msg):
    req = httpx.Request("POST", "https://api.groq.com/x")
    return openai.RateLimitError(msg, response=httpx.Response(429, request=req), body=None)


def test_key_rotation_and_cooldown(monkeypatch):
    s = llm_mod.settings
    monkeypatch.setattr(s, "ai_api_key", "key-A")
    monkeypatch.setattr(s, "ai_api_keys", ["key-B", "key-A"])  # duplicate ignored
    monkeypatch.setattr(s, "ai_fallback_api_key", "key-C")
    monkeypatch.setattr(s, "ai_model", "big,small")
    monkeypatch.setattr(s, "ai_fallback_model", "")
    order = [(c.api_key, c.model) for c in llm_mod.candidates()]
    assert order == [("key-A", "big"), ("key-B", "big"), ("key-C", "big"),
                     ("key-A", "small"), ("key-B", "small"), ("key-C", "small")]

    calls = []

    class FakeCompletions:
        def __init__(self, key):
            self.key = key

        def create(self, **kw):
            calls.append((self.key, kw["model"]))
            if self.key == "key-A":
                raise _rate_limit("Rate limit reached ... Please try again in 9m30s.")  # daily quota gone
            return SimpleNamespace(choices=[SimpleNamespace(message="hello")], usage=None)

    client = LLMClient()
    monkeypatch.setattr(client, "_client", lambda c: SimpleNamespace(
        chat=SimpleNamespace(completions=FakeCompletions(c.api_key))))
    assert client.chat([], []) == "hello"
    assert calls == [("key-A", "big"), ("key-B", "big")]
    calls.clear()
    assert client.chat([], []) == "hello"
    assert calls == [("key-B", "big")]  # key A skipped while on cooldown
