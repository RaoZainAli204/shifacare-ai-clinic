"""All settings come from environment variables (see .env.example).

The demo "clinic date" lives here and only here: every other module asks
`clinic_today()` / `clinic_now()` instead of reading the real clock.
"""
from __future__ import annotations

import os
from datetime import date, datetime, time

from dotenv import load_dotenv

load_dotenv()


def _env(name: str, default: str = "") -> str:
    value = os.getenv(name)
    return value.strip() if value and value.strip() else default


class Settings:
    # Database (Supabase Postgres connection string)
    database_url: str = _env("DATABASE_URL")

    # Auth
    jwt_secret: str = _env("JWT_SECRET", "dev-only-secret-change-me")
    jwt_hours: int = int(_env("JWT_HOURS", "168"))

    # Fixed demo date: "today" for the whole app
    clinic_today: date = date.fromisoformat(_env("CLINIC_TODAY", "2026-12-15"))
    clinic_now_time: time = time.fromisoformat(_env("CLINIC_NOW_TIME", "09:00"))
    clinic_timezone: str = _env("CLINIC_TIMEZONE", "Asia/Karachi")
    booking_horizon_days: int = int(_env("BOOKING_HORIZON_DAYS", "60"))

    # AI provider (any OpenAI-compatible API). Default: Groq free tier.
    # AI_MODEL may list several models (comma separated), tried in order.
    # AI_API_KEYS may list extra keys (comma separated, ideally from different Groq accounts);
    # they are rotated automatically when one is rate limited or out of daily quota.
    ai_api_key: str = _env("AI_API_KEY") or _env("GROQ_API_KEY")
    ai_api_keys: list[str] = [k.strip() for k in _env("AI_API_KEYS").split(",") if k.strip()]
    ai_base_url: str = _env("AI_BASE_URL", "https://api.groq.com/openai/v1")
    ai_model: str = _env("AI_MODEL", "openai/gpt-oss-120b,openai/gpt-oss-20b")
    # Optional second provider, used when the first one fails / is rate limited
    ai_fallback_api_key: str = _env("AI_FALLBACK_API_KEY")
    ai_fallback_base_url: str = _env("AI_FALLBACK_BASE_URL")
    ai_fallback_model: str = _env("AI_FALLBACK_MODEL")
    ai_timeout_seconds: float = float(_env("AI_TIMEOUT_SECONDS", "30"))

    # Comma separated list of allowed browser origins ("*" = any)
    cors_origins: list[str] = [o.strip() for o in _env("CORS_ORIGINS", "*").split(",") if o.strip()]


settings = Settings()


def clinic_today() -> date:
    return settings.clinic_today


def clinic_now() -> datetime:
    """The app's notion of 'now' (naive datetime in clinic local time)."""
    return datetime.combine(settings.clinic_today, settings.clinic_now_time)
