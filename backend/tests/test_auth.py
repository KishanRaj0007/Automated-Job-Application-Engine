"""Accounts: registration rules, CSRF, login/logout, password reset, admin-only routes."""
from urllib.parse import parse_qs, urlparse

from conftest import ADMIN_EMAIL, PASSWORD, new_client


def test_mutations_need_the_csrf_header(app):
    c = new_client(app)
    r = c.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD}, headers={"X-Requested-With": ""})
    assert r.status_code == 403


def test_registration_is_invite_only_after_the_first_account(app, admin):
    c = new_client(app)
    r = c.post("/api/auth/register", json={"email": "stranger@example.com", "password": PASSWORD})
    assert r.status_code == 403

    inv = admin.post("/api/admin/invites", json={"email": "invited@example.com", "days": 1}).json()
    # an invite locked to one e-mail cannot be used by another
    r = c.post("/api/auth/register", json={"email": "other@example.com", "password": PASSWORD, "invite": inv["code"]})
    assert r.status_code == 403
    r = c.post("/api/auth/register", json={"email": "invited@example.com", "password": PASSWORD, "invite": inv["code"]})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["is_admin"] is False
    # single use
    r = new_client(app).post("/api/auth/register", json={"email": "invited2@example.com", "password": PASSWORD, "invite": inv["code"]})
    assert r.status_code == 403


def test_weak_passwords_are_rejected(app, admin):
    inv = admin.post("/api/admin/invites", json={"email": "weak@example.com", "days": 1}).json()
    r = new_client(app).post("/api/auth/register", json={"email": "weak@example.com", "password": "password", "invite": inv["code"]})
    assert r.status_code == 400


def test_login_logout_and_session(app):
    c = new_client(app)
    assert c.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": "wrong-Passw0rd!"}).status_code == 401
    assert c.get("/api/auth/me").status_code == 401
    r = c.post("/api/auth/login", json={"email": ADMIN_EMAIL, "password": PASSWORD})
    assert r.status_code == 200
    assert c.get("/api/auth/me").json()["email"] == ADMIN_EMAIL
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401


def test_password_reset_link_signs_out_other_sessions(app, admin, make_user):
    user_client, user = make_user()
    link = admin.post(f"/api/admin/users/{user['id']}/reset-link").json()["link"]
    token = parse_qs(urlparse(link).query)["token"][0]

    fresh = new_client(app)
    r = fresh.post("/api/auth/reset", json={"token": token, "password": "N3w-Passw0rd!!"})
    assert r.status_code == 200, r.text
    # the old session was revoked, the new password works, the token is single-use
    assert user_client.get("/api/auth/me").status_code == 401
    assert new_client(app).post("/api/auth/login", json={"email": user["email"], "password": "N3w-Passw0rd!!"}).status_code == 200
    assert new_client(app).post("/api/auth/reset", json={"token": token, "password": "An0ther-Pass!!"}).status_code == 400


def test_forgot_password_does_not_reveal_accounts(app):
    c = new_client(app)
    a = c.post("/api/auth/forgot", json={"email": ADMIN_EMAIL}).json()
    b = c.post("/api/auth/forgot", json={"email": "nobody@example.com"}).json()
    assert a == b


def test_admin_routes_are_admin_only(make_user):
    c, _ = make_user()
    assert c.get("/api/admin/users").status_code == 403
    assert c.get("/api/admin/settings").status_code == 403
    assert c.post("/api/admin/tick").status_code == 403


def test_admin_cannot_remove_their_own_admin_rights(admin):
    me = admin.get("/api/auth/me").json()
    r = admin.patch(f"/api/admin/users/{me['id']}", json={"is_admin": False})
    assert r.status_code == 400


def test_secret_settings_are_masked(admin):
    r = admin.put("/api/admin/settings", json={"values": {"groq_api_key": "gsk_live_secret_value_1234"}})
    assert r.status_code == 200, r.text
    row = next(s for s in admin.get("/api/admin/settings").json() if s["key"] == "groq_api_key")
    assert "secret_value" not in str(row["value"]) and str(row["value"]).endswith("1234")
    # saving the masked placeholder back must not overwrite the real key
    admin.put("/api/admin/settings", json={"values": {"groq_api_key": row["value"]}})
    from app.services.settings_store import get_setting

    assert get_setting("groq_api_key") == "gsk_live_secret_value_1234"
    admin.put("/api/admin/settings", json={"values": {"groq_api_key": ""}})
