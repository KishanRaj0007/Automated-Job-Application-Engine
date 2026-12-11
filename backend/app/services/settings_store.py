"""Runtime-editable system settings (admin panel) with env-var fallback."""
from __future__ import annotations

import time
from typing import Any

from sqlalchemy.orm import Session

from ..config import settings as env
from ..db import SessionLocal
from ..models import SystemSetting
from ..security import decrypt, encrypt

# key -> (env attribute, is_secret, description)
SETTING_DEFS: dict[str, tuple[str | None, bool, str]] = {
    "registration_mode": ("registration_mode", False, "open | invite | closed"),
    "public_url": ("public_url", False, "Public base URL of the site"),
    "gemini_api_key": ("gemini_api_key", True, "Google AI Studio key (free tier)"),
    "gemini_model": ("gemini_model", False, "Gemini model"),
    "gemini_rpd": (None, False, "Gemini daily request budget"),
    "groq_api_key": ("groq_api_key", True, "Groq API key (free tier)"),
    "groq_model": ("groq_model", False, "Groq model"),
    "groq_rpd": (None, False, "Groq daily request budget"),
    "openrouter_api_key": ("openrouter_api_key", True, "OpenRouter key (free models)"),
    "openrouter_model": ("openrouter_model", False, "OpenRouter model"),
    "openrouter_rpd": (None, False, "OpenRouter daily request budget"),
    "ollama_url": ("ollama_url", False, "Local Ollama base URL"),
    "ollama_model": ("ollama_model", False, "Ollama model"),
    "custom_llm_base_url": ("custom_llm_base_url", False, "Any OpenAI-compatible endpoint"),
    "custom_llm_api_key": ("custom_llm_api_key", True, "Key for the custom endpoint"),
    "custom_llm_model": ("custom_llm_model", False, "Model for the custom endpoint"),
    "custom_llm_rpd": (None, False, "Custom endpoint daily request budget"),
    "llm_provider_order": (None, False, "Preferred provider order"),
    "google_client_id": ("google_client_id", False, "Google OAuth client id"),
    "google_client_secret": ("google_client_secret", True, "Google OAuth client secret"),
    "smtp_host": ("smtp_host", False, "SMTP host"),
    "smtp_port": ("smtp_port", False, "SMTP port"),
    "smtp_user": ("smtp_user", False, "SMTP user"),
    "smtp_password": ("smtp_password", True, "SMTP password / app password"),
    "smtp_from": ("smtp_from", False, "From address"),
    "smtp_tls": ("smtp_tls", False, "Use STARTTLS"),
    "adzuna_app_id": ("adzuna_app_id", False, "Adzuna app id (free)"),
    "adzuna_app_key": ("adzuna_app_key", True, "Adzuna app key (free)"),
    "jooble_api_key": ("jooble_api_key", True, "Jooble API key (free)"),
    "vapid_public_key": ("vapid_public_key", False, "Web-push public key"),
    "vapid_private_key": ("vapid_private_key", True, "Web-push private key"),
    "db_size_limit_mb": ("db_size_limit_mb", False, "Database quota (MB) of your free host"),
    "global_daily_apply_cap": (None, False, "Hard cap on applications/day per user (admin)"),
    "job_retention_days": (None, False, "Delete untouched inactive jobs after N days"),
    "log_retention_days": (None, False, "Delete activity logs after N days"),
    "browser_enabled": (None, False, "Allow browser automation on this host"),
}

DEFAULTS: dict[str, Any] = {
    "gemini_rpd": 200,
    "groq_rpd": 900,
    "openrouter_rpd": 45,
    "custom_llm_rpd": 500,
    "llm_provider_order": ["gemini", "groq", "openrouter", "custom", "ollama"],
    "global_daily_apply_cap": 80,
    "job_retention_days": 45,
    "log_retention_days": 90,
    "browser_enabled": True,
}

_cache: dict[str, tuple[float, Any]] = {}
_TTL = 15.0


def _env_value(key: str) -> Any:
    attr = SETTING_DEFS.get(key, (None, False, ""))[0]
    if attr:
        return getattr(env, attr, None)
    return None


def get_setting(key: str, default: Any = None, db: Session | None = None) -> Any:
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < _TTL:
        val = hit[1]
    else:
        own = db is None
        db = db or SessionLocal()
        try:
            row = db.get(SystemSetting, key)
            val = None
            if row is not None and row.value not in (None, ""):
                val = decrypt(row.value) if row.is_secret and isinstance(row.value, str) else row.value
        finally:
            if own:
                db.close()
        _cache[key] = (now, val)
    if val in (None, ""):
        ev = _env_value(key)
        if ev not in (None, ""):
            return ev
        if key in DEFAULTS:
            return DEFAULTS[key]
        return default
    return val


def set_setting(db: Session, key: str, value: Any) -> None:
    is_secret = SETTING_DEFS.get(key, (None, False, ""))[1]
    stored = encrypt(str(value)) if (is_secret and value not in (None, "")) else value
    row = db.get(SystemSetting, key)
    if row is None:
        row = SystemSetting(key=key, value=stored, is_secret=is_secret)
        db.add(row)
    else:
        row.value = stored
        row.is_secret = is_secret
    db.commit()
    _cache.pop(key, None)


def public_settings_view(db: Session) -> list[dict]:
    """Settings for the admin UI; secrets are masked."""
    out = []
    for key, (_, secret, desc) in SETTING_DEFS.items():
        val = get_setting(key, db=db)
        row = db.get(SystemSetting, key)
        source = "admin" if (row is not None and row.value not in (None, "")) else ("env" if _env_value(key) not in (None, "") else "default")
        if secret:
            display = ("•" * 8 + str(val)[-4:]) if val else ""
        else:
            display = val
        out.append({"key": key, "value": display, "secret": secret, "description": desc, "source": source, "set": bool(val)})
    return out


def clear_cache() -> None:
    _cache.clear()
