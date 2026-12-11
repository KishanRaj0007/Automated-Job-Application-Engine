"""Application configuration.

Everything is configured through environment variables (or a `.env` file).
Most operational settings (LLM keys, SMTP, Google OAuth, registration mode, …)
can additionally be overridden at runtime by the super-admin from the Admin
panel; those overrides live in the `system_settings` table and take precedence
over the environment (see `app.services.settings_store`).
"""
from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "Venator"
    environment: str = "production"  # "development" enables extra logging + relaxed cookies
    public_url: str = "http://localhost:8000"

    # Storage / database
    data_dir: str = str(BASE_DIR / "data")
    database_url: str = ""  # default: sqlite file inside data_dir
    db_size_limit_mb: int = 500  # free-tier quota of your DB host, used by the resource advisor
    db_pool_size: int = 5

    # Security
    secret_key: str = ""  # REQUIRED in production. If empty, one is generated & persisted in data_dir.
    session_days: int = 30
    admin_email: str = ""  # this e-mail becomes super-admin on registration
    registration_mode: str = "invite"  # open | invite | closed (first user can always register)

    # Background worker
    run_worker: bool = True  # run the scheduler/worker inside the web process
    worker_id: str = ""
    tick_token: str = ""  # shared secret for the external /api/system/tick endpoint (cron-job.org etc.)
    worker_poll_seconds: int = 20
    max_browser_concurrency: int = 1

    # Tooling
    pdflatex_path: str = "pdflatex"
    chromium_path: str = ""  # leave empty to use Playwright's bundled Chromium
    browser_headless: bool = True

    # Optional AI providers (all have free tiers – none is mandatory)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    ollama_url: str = ""
    ollama_model: str = "llama3.1:8b"
    custom_llm_base_url: str = ""
    custom_llm_api_key: str = ""
    custom_llm_model: str = ""

    # Google (Gmail + Calendar) OAuth – free Google Cloud project
    google_client_id: str = ""
    google_client_secret: str = ""

    # SMTP for password-reset / notification e-mails (e.g. Gmail + app password, Brevo free tier)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_tls: bool = True

    # Optional free job-API keys
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    jooble_api_key: str = ""

    # Web push (VAPID) – generated automatically when empty
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""

    @property
    def is_dev(self) -> bool:
        return self.environment.lower().startswith("dev")

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            url = self.database_url
            # Heroku/Supabase style URLs -> SQLAlchemy psycopg3 driver
            if url.startswith("postgres://"):
                url = "postgresql+psycopg://" + url[len("postgres://"):]
            elif url.startswith("postgresql://"):
                url = "postgresql+psycopg://" + url[len("postgresql://"):]
            return url
        Path(self.data_dir).mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{Path(self.data_dir) / 'venator.db'}"

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")

    @property
    def resolved_secret_key(self) -> str:
        if self.secret_key:
            return self.secret_key
        path = Path(self.data_dir) / "secret.key"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            return path.read_text().strip()
        key = secrets.token_urlsafe(48)
        path.write_text(key)
        return key

    @property
    def cookie_secure(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def resolved_worker_id(self) -> str:
        return self.worker_id or f"{os.uname().nodename}-{os.getpid()}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
