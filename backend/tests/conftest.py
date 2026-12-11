"""Test setup.

Every test runs against a throw-away SQLite database in a temporary folder.
No test talks to a real job site, e-mail account or AI provider: AI keys are
removed from the environment, and the apply-engine test drives a local HTML
form served from tests/fixtures/apply_form.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="venator-test-")
os.environ.update({
    "DATA_DIR": _TMP,
    "DATABASE_URL": f"sqlite:///{_TMP}/test.db",
    "ENVIRONMENT": "development",
    "RUN_WORKER": "false",
    "PUBLIC_URL": "http://testserver",
    "SECRET_KEY": "test-only-secret-key-0123456789abcdefghijklmnopqrstuvwxyz",
    "REGISTRATION_MODE": "invite",
    "ADMIN_EMAIL": "",
})
for _k in ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OLLAMA_URL", "CUSTOM_LLM_BASE_URL", "SMTP_HOST",
           "GOOGLE_CLIENT_ID", "ADZUNA_APP_ID", "JOOBLE_API_KEY"):
    os.environ.pop(_k, None)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
CSRF = {"X-Requested-With": "venator"}
ADMIN_EMAIL = "admin@example.com"
PASSWORD = "Str0ng-Passw0rd!"


def new_client(app) -> TestClient:
    c = TestClient(app, base_url="http://testserver")
    c.headers.update(CSRF)
    return c


@pytest.fixture(scope="session")
def app():
    """Starts the app once (creates tables, seeds companies) and registers the
    first account, which must become the super-admin."""
    from app.main import app as fastapi_app

    with TestClient(fastapi_app) as boot:
        st = boot.get("/api/auth/status").json()
        assert st["needs_setup"] is True
        r = boot.post("/api/auth/register", json={"email": ADMIN_EMAIL, "password": PASSWORD, "name": "Admin"}, headers=CSRF)
        assert r.status_code == 200, r.text
        assert r.json()["user"]["is_admin"] is True
        fastapi_app.state.admin_cookies = dict(boot.cookies)
        yield fastapi_app


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.security import login_limiter, reset_limiter

    login_limiter.events.clear()
    reset_limiter.events.clear()
    yield


@pytest.fixture
def admin(app) -> TestClient:
    c = new_client(app)
    c.cookies.update(app.state.admin_cookies)
    return c


@pytest.fixture
def db(app):
    from app.db import SessionLocal

    s = SessionLocal()
    yield s
    s.close()


_counter = {"n": 0}


@pytest.fixture
def make_user(app, admin):
    """Creates a regular user through the real invite flow and returns a logged-in client."""

    def _make(email: str | None = None) -> tuple[TestClient, dict]:
        _counter["n"] += 1
        email = email or f"user{_counter['n']}@example.com"
        inv = admin.post("/api/admin/invites", json={"email": email, "days": 1})
        assert inv.status_code == 200, inv.text
        c = new_client(app)
        r = c.post("/api/auth/register", json={"email": email, "password": PASSWORD, "name": email.split("@")[0], "invite": inv.json()["code"]})
        assert r.status_code == 200, r.text
        return c, r.json()["user"]

    return _make
