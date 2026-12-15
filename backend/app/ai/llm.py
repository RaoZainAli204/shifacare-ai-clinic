"""OpenAI-compatible chat client with key rotation and model fallback.

Default: Groq free tier. Order of attempts for every request:
    gpt-oss-120b on key 1, key 2, key 3 ...  then  gpt-oss-20b on key 1, key 2, key 3 ...
Each (key, model) pair has its own Groq rate-limit bucket (per account). A pair that is
rate limited for longer than a few seconds (e.g. daily quota used up) or has a bad key is put
on cooldown and skipped until it recovers, so the next account takes over automatically.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Any

import openai
from openai import OpenAI

from ..config import settings

log = logging.getLogger(__name__)

MAX_RATE_LIMIT_WAIT = 12.0  # seconds we are willing to wait for a per-minute budget to refill


class AIUnavailable(Exception):
    """Every configured key/model failed (rate limit, outage, timeout, bad key...)."""


@dataclass(frozen=True)
class Candidate:
    base_url: str
    api_key: str
    model: str
    key_no: int

    @property
    def label(self) -> str:
        return f"{self.model} [key {self.key_no} …{self.api_key[-4:]}]"


def _keys() -> list[tuple[str, str]]:
    """(base_url, key) pairs, de-duplicated, in priority order."""
    out: list[tuple[str, str]] = []
    for k in [settings.ai_api_key, *settings.ai_api_keys]:
        if k and (settings.ai_base_url, k) not in out:
            out.append((settings.ai_base_url, k))
    if settings.ai_fallback_api_key:
        base = settings.ai_fallback_base_url or settings.ai_base_url
        if (base, settings.ai_fallback_api_key) not in out:
            out.append((base, settings.ai_fallback_api_key))
    return out


def _models() -> list[str]:
    models = [m.strip() for m in settings.ai_model.split(",") if m.strip()]
    for m in (settings.ai_fallback_model or "").split(","):
        if m.strip() and m.strip() not in models:
            models.append(m.strip())
    return models


def candidates() -> list[Candidate]:
    keys = _keys()
    return [Candidate(base, key, model, i + 1) for model in _models() for i, (base, key) in enumerate(keys)]


def parse_retry_after(message: str) -> float | None:
    """Groq says e.g. 'Please try again in 3.87s' or 'in 7m12.5s' or 'in 1h2m3s'."""
    m = re.search(r"try again in ((?:\d+h)?(?:\d+m)?(?:[\d.]+s)?)", message)
    if not m or not m.group(1):
        return None
    total = 0.0
    for value, unit in re.findall(r"([\d.]+)([hms])", m.group(1)):
        total += float(value) * {"h": 3600, "m": 60, "s": 1}[unit]
    return total or None


class LLMClient:
    def __init__(self) -> None:
        self._clients: dict[tuple[str, str], OpenAI] = {}
        self._cooldown_until: dict[tuple[str, str], float] = {}  # (key, model) -> epoch seconds
        self._lock = threading.Lock()

    def configured(self) -> bool:
        return bool(candidates())

    def _client(self, c: Candidate) -> OpenAI:
        key = (c.base_url, c.api_key)
        if key not in self._clients:
            # no SDK retries: on a 429 we move straight to the next key/model instead of waiting
            self._clients[key] = OpenAI(base_url=c.base_url, api_key=c.api_key,
                                        timeout=settings.ai_timeout_seconds, max_retries=0)
        return self._clients[key]

    def _cool(self, c: Candidate, seconds: float, why: str) -> None:
        with self._lock:
            self._cooldown_until[(c.api_key, c.model)] = time.time() + seconds
        log.warning("AI %s on cooldown for %.0fs (%s)", c.label, seconds, why)

    def _available(self, c: Candidate) -> bool:
        return self._cooldown_until.get((c.api_key, c.model), 0) <= time.time()

    def _try(self, cand: Candidate, messages: list[dict], tools: list[dict], errors: list[str],
             waits: list[float]) -> Any | None:
        kwargs: dict[str, Any] = {
            "model": cand.model,
            "messages": messages,
            "tools": tools,
            "tool_choice": "auto",
            "temperature": 0.2,
            # Groq counts max_tokens against the per-minute token budget, so keep it modest.
            "max_tokens": 600,
        }
        if "gpt-oss" in cand.model:
            kwargs["extra_body"] = {"reasoning_effort": "low"}  # faster, fewer tokens
        for attempt in range(2):
            started = time.time()
            try:
                resp = self._client(cand).chat.completions.create(**kwargs)
                if not resp.choices:
                    raise RuntimeError("empty response")
                usage = getattr(resp, "usage", None)
                log.info("AI ok %s in %.1fs (tokens %s)", cand.label, time.time() - started,
                         getattr(usage, "total_tokens", "?"))
                return resp.choices[0].message
            except openai.RateLimitError as e:
                wait = parse_retry_after(str(e)) or 60.0
                errors.append(f"{cand.label}: rate limited ({wait:.0f}s)")
                if wait <= MAX_RATE_LIMIT_WAIT:
                    waits.append(wait)  # per-minute budget: worth a short wait
                else:
                    self._cool(cand, wait, "quota")  # daily quota etc.: skip this key for now
                return None
            except openai.AuthenticationError as e:
                errors.append(f"{cand.label}: bad key")
                self._cool(cand, 3600, f"auth error: {e}")
                return None
            except openai.BadRequestError as e:
                # Groq returns 400 "tool_use_failed" when the model writes a malformed tool call:
                # worth one retry on the same model.
                errors.append(f"{cand.label}: {e}")
                log.warning("AI bad request (%s, attempt %s): %s", cand.label, attempt + 1, e)
                if "tool_use_failed" not in str(e):
                    return None
            except openai.NotFoundError as e:  # model retired
                errors.append(f"{cand.label}: model not found")
                self._cool(cand, 3600, f"not found: {e}")
                return None
            except Exception as e:  # timeout, 5xx, network ...
                errors.append(f"{cand.label}: {type(e).__name__}: {e}")
                log.warning("AI call failed (%s): %s", cand.label, e)
                return None
        return None

    def chat(self, messages: list[dict], tools: list[dict]) -> Any:
        """Return the assistant message (with .content / .tool_calls) from the first key/model that answers.

        If every available pair was only briefly rate limited (per-minute budget), wait that long
        and try one more round.
        """
        errors: list[str] = []
        for round_no in range(2):
            waits: list[float] = []
            pool = [c for c in candidates() if self._available(c)]
            if not pool:  # everything cooling down: try them all anyway rather than fail outright
                pool = candidates()
            for cand in pool:
                msg = self._try(cand, messages, tools, errors, waits)
                if msg is not None:
                    return msg
            if round_no == 0 and waits:
                time.sleep(min(waits) + 0.5)
                continue
            break
        log.error("AI unavailable: %s", "; ".join(errors))
        raise AIUnavailable("; ".join(errors) or "No AI provider configured")


llm = LLMClient()
