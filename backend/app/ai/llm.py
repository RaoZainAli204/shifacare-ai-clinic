"""OpenAI-compatible chat client with model/provider fallback.

Default: Groq free tier, `openai/gpt-oss-120b` with `openai/gpt-oss-20b` as backup
(each Groq model has its own rate-limit bucket). AI_MODEL may list several models,
comma separated; an optional second provider can be set with AI_FALLBACK_*.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import openai
from openai import OpenAI

from ..config import settings

log = logging.getLogger(__name__)


class AIUnavailable(Exception):
    """Every configured model failed (rate limit, outage, timeout, bad key...)."""


@dataclass(frozen=True)
class Candidate:
    base_url: str
    api_key: str
    model: str


def _candidates() -> list[Candidate]:
    out: list[Candidate] = []
    if settings.ai_api_key:
        for m in settings.ai_model.split(","):
            if m.strip():
                out.append(Candidate(settings.ai_base_url, settings.ai_api_key, m.strip()))
    if settings.ai_fallback_api_key and settings.ai_fallback_model:
        base = settings.ai_fallback_base_url or settings.ai_base_url
        for m in settings.ai_fallback_model.split(","):
            if m.strip():
                out.append(Candidate(base, settings.ai_fallback_api_key, m.strip()))
    return out


class LLMClient:
    def __init__(self) -> None:
        self._clients: dict[tuple[str, str], OpenAI] = {}

    def configured(self) -> bool:
        return bool(_candidates())

    def _client(self, c: Candidate) -> OpenAI:
        key = (c.base_url, c.api_key)
        if key not in self._clients:
            # no SDK retries: on a 429 we move straight to the next model instead of waiting
            self._clients[key] = OpenAI(base_url=c.base_url, api_key=c.api_key,
                                        timeout=settings.ai_timeout_seconds, max_retries=0)
        return self._clients[key]

    def chat(self, messages: list[dict], tools: list[dict]) -> Any:
        """Return the assistant message (with .content / .tool_calls) from the first model that answers."""
        errors: list[str] = []
        for cand in _candidates():
            kwargs: dict[str, Any] = {
                "model": cand.model,
                "messages": messages,
                "tools": tools,
                "tool_choice": "auto",
                "temperature": 0.2,
                "max_tokens": 1024,
            }
            if "gpt-oss" in cand.model:
                kwargs["extra_body"] = {"reasoning_effort": "low"}  # faster, fewer tokens
            for attempt in range(2):
                try:
                    resp = self._client(cand).chat.completions.create(**kwargs)
                    if not resp.choices:
                        raise RuntimeError("empty response")
                    return resp.choices[0].message
                except openai.BadRequestError as e:
                    # Groq returns 400 "tool_use_failed" when the model writes a malformed tool call:
                    # worth one retry on the same model.
                    errors.append(f"{cand.model}: {e}")
                    log.warning("AI bad request (%s, attempt %s): %s", cand.model, attempt + 1, e)
                    if "tool_use_failed" not in str(e):
                        break
                except Exception as e:  # rate limit, timeout, 5xx, auth ...
                    errors.append(f"{cand.model}: {type(e).__name__}: {e}")
                    log.warning("AI call failed (%s): %s", cand.model, e)
                    break
        raise AIUnavailable("; ".join(errors) or "No AI provider configured")


llm = LLMClient()
