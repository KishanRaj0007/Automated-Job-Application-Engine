"""Optional AI layer over free OpenAI-compatible endpoints.

Providers (all free tiers, none mandatory): Google Gemini (AI Studio key), Groq,
OpenRouter ":free" models, a local Ollama, or any OpenAI-compatible endpoint.
Each provider has a daily request budget (admin-editable). Calls fall through
the provider chain; on quota exhaustion the app silently uses its rule-based
logic instead, so nothing ever *depends* on AI.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select

from ...db import SessionLocal, utcnow
from ...models import LLMCache, LLMUsage
from ..settings_store import get_setting

log = logging.getLogger("venator.llm")
_lock = threading.Lock()


@dataclass
class Provider:
    name: str
    base_url: str
    api_key: str
    model: str
    rpd: int
    min_interval: float  # seconds between calls (RPM friendliness)


def providers() -> list[Provider]:
    out: dict[str, Provider] = {}
    key = get_setting("gemini_api_key")
    if key:
        out["gemini"] = Provider("gemini", "https://generativelanguage.googleapis.com/v1beta/openai", key, get_setting("gemini_model") or "gemini-2.5-flash", int(get_setting("gemini_rpd") or 200), 6.5)
    key = get_setting("groq_api_key")
    if key:
        out["groq"] = Provider("groq", "https://api.groq.com/openai/v1", key, get_setting("groq_model") or "llama-3.3-70b-versatile", int(get_setting("groq_rpd") or 900), 2.2)
    key = get_setting("openrouter_api_key")
    if key:
        out["openrouter"] = Provider("openrouter", "https://openrouter.ai/api/v1", key, get_setting("openrouter_model") or "meta-llama/llama-3.3-70b-instruct:free", int(get_setting("openrouter_rpd") or 45), 3.5)
    url = get_setting("custom_llm_base_url")
    if url:
        out["custom"] = Provider("custom", url.rstrip("/"), get_setting("custom_llm_api_key") or "", get_setting("custom_llm_model") or "", int(get_setting("custom_llm_rpd") or 500), 1.0)
    url = get_setting("ollama_url")
    if url:
        out["ollama"] = Provider("ollama", url.rstrip("/") + "/v1", "ollama", get_setting("ollama_model") or "llama3.1:8b", 100000, 0.0)
    order = get_setting("llm_provider_order") or ["gemini", "groq", "openrouter", "custom", "ollama"]
    ordered = [out[n] for n in order if n in out] + [p for n, p in out.items() if n not in order]
    return ordered


def _today() -> str:
    return utcnow().strftime("%Y-%m-%d")


def usage_today() -> dict[str, dict]:
    db = SessionLocal()
    try:
        rows = db.scalars(select(LLMUsage).where(LLMUsage.day == _today())).all()
        return {r.provider: {"requests": r.requests, "errors": r.errors, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out, "rate_limited_until": r.rate_limited_until} for r in rows}
    finally:
        db.close()


def remaining_budget() -> int:
    used = usage_today()
    total = 0
    for p in providers():
        u = used.get(p.name, {})
        if u.get("rate_limited_until") and u["rate_limited_until"] > utcnow() + timedelta(hours=1):
            continue
        total += max(0, p.rpd - u.get("requests", 0))
    return total


def is_available() -> bool:
    return remaining_budget() > 0


def _record(provider: str, ok: bool, tin: int = 0, tout: int = 0, limited_for: float | None = None) -> None:
    db = SessionLocal()
    try:
        day = _today()
        row = db.scalar(select(LLMUsage).where(LLMUsage.day == day, LLMUsage.provider == provider))
        if row is None:
            row = LLMUsage(day=day, provider=provider, requests=0, errors=0, tokens_in=0, tokens_out=0)
            db.add(row)
        row.requests = (row.requests or 0) + 1
        if not ok:
            row.errors = (row.errors or 0) + 1
        row.tokens_in = (row.tokens_in or 0) + tin
        row.tokens_out = (row.tokens_out or 0) + tout
        if limited_for:
            row.rate_limited_until = utcnow() + timedelta(seconds=limited_for)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


_last_call: dict[str, float] = {}


class LLMUnavailable(Exception):
    pass


def chat(
    messages: list[dict],
    purpose: str = "general",
    json_mode: bool = False,
    temperature: float = 0.2,
    max_tokens: int = 1500,
    cache: bool = True,
    timeout: float = 60.0,
) -> str:
    """Return the assistant message text. Raises LLMUnavailable when no
    provider has budget left or all fail."""
    key = hashlib.sha256(json.dumps([purpose, messages, json_mode], sort_keys=True).encode()).hexdigest()
    if cache:
        db = SessionLocal()
        try:
            hit = db.get(LLMCache, key)
            if hit:
                return hit.response
        finally:
            db.close()
    used = usage_today()
    errors = []
    for p in providers():
        u = used.get(p.name, {})
        if u.get("requests", 0) >= p.rpd:
            continue
        rl = u.get("rate_limited_until")
        if rl and rl > utcnow():
            continue
        with _lock:
            wait = p.min_interval - (time.monotonic() - _last_call.get(p.name, 0))
            if wait > 0:
                time.sleep(min(wait, 10))
            _last_call[p.name] = time.monotonic()
        body: dict[str, Any] = {"model": p.model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if json_mode and p.name in ("gemini", "groq", "openrouter", "custom"):
            body["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if p.api_key:
            headers["Authorization"] = f"Bearer {p.api_key}"
        if p.name == "openrouter":
            headers["X-Title"] = "Venator"
        try:
            r = httpx.post(f"{p.base_url}/chat/completions", json=body, headers=headers, timeout=timeout)
        except httpx.HTTPError as e:
            _record(p.name, False)
            errors.append(f"{p.name}: {e}")
            continue
        if r.status_code == 429:
            retry = r.headers.get("retry-after")
            txt = r.text.lower()
            daily = "per day" in txt or "daily" in txt or "quota" in txt
            _record(p.name, False, limited_for=(6 * 3600 if daily else float(retry or 60)))
            errors.append(f"{p.name}: rate limited")
            continue
        if r.status_code >= 400:
            _record(p.name, False)
            errors.append(f"{p.name}: HTTP {r.status_code} {r.text[:200]}")
            if r.status_code in (400,) and "response_format" in body:
                # some models do not support JSON mode – retry once without it
                body.pop("response_format", None)
                try:
                    r = httpx.post(f"{p.base_url}/chat/completions", json=body, headers=headers, timeout=timeout)
                except httpx.HTTPError:
                    continue
                if r.status_code >= 400:
                    continue
            else:
                continue
        try:
            data = r.json()
            text = data["choices"][0]["message"]["content"] or ""
            usage = data.get("usage") or {}
        except Exception as e:
            _record(p.name, False)
            errors.append(f"{p.name}: bad response {e}")
            continue
        _record(p.name, True, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
        if cache and text:
            db = SessionLocal()
            try:
                db.merge(LLMCache(key=key, purpose=purpose, response=text))
                db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()
        return text
    raise LLMUnavailable("; ".join(errors) or "No AI provider configured or daily budget exhausted")


def chat_json(messages: list[dict], purpose: str = "general", **kw) -> dict | list:
    text = chat(messages, purpose=purpose, json_mode=True, **kw)
    return parse_json(text)


def parse_json(text: str) -> Any:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    m = re.search(r"(\{.*\}|\[.*\])", t, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    raise ValueError("AI returned invalid JSON")


def test_provider(name: str) -> dict:
    for p in providers():
        if p.name == name:
            t0 = time.monotonic()
            try:
                headers = {"Authorization": f"Bearer {p.api_key}"} if p.api_key else {}
                r = httpx.post(f"{p.base_url}/chat/completions", headers=headers, timeout=30,
                               json={"model": p.model, "messages": [{"role": "user", "content": "Reply with the single word OK."}], "max_tokens": 5})
                ok = r.status_code < 400
                _record(p.name, ok)
                return {"ok": ok, "status": r.status_code, "latency_ms": int((time.monotonic() - t0) * 1000), "detail": r.text[:300] if not ok else (r.json()["choices"][0]["message"]["content"] or "")[:50]}
            except Exception as e:
                return {"ok": False, "detail": str(e)}
    return {"ok": False, "detail": "provider not configured"}
