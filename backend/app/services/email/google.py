"""Google OAuth (free Google Cloud project, no billing) for Calendar and,
optionally, Gmail read-only access. Tokens are stored encrypted."""
from __future__ import annotations

import base64
import time
from datetime import datetime
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import IntegrationAccount
from ...security import decrypt, encrypt
from ..settings_store import get_setting

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE_CAL = "https://www.googleapis.com/auth/calendar.events"
SCOPE_GMAIL = "https://www.googleapis.com/auth/gmail.readonly"
BASE_SCOPES = ["openid", "email"]

_token_cache: dict[int, tuple[str, float]] = {}


class GoogleError(Exception):
    pass


def configured() -> bool:
    return bool(get_setting("google_client_id") and get_setting("google_client_secret"))


def redirect_uri() -> str:
    base = (get_setting("public_url") or "").rstrip("/")
    return f"{base}/api/integrations/google/callback"


def auth_url(state: str, gmail: bool) -> str:
    scopes = BASE_SCOPES + [SCOPE_CAL] + ([SCOPE_GMAIL] if gmail else [])
    q = {
        "client_id": get_setting("google_client_id"), "redirect_uri": redirect_uri(), "response_type": "code",
        "scope": " ".join(scopes), "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state,
    }
    return f"{AUTH_URL}?{urlencode(q)}"


def exchange_code(db: Session, user_id: int, code: str) -> IntegrationAccount:
    r = httpx.post(TOKEN_URL, data={
        "code": code, "client_id": get_setting("google_client_id"), "client_secret": get_setting("google_client_secret"),
        "redirect_uri": redirect_uri(), "grant_type": "authorization_code"}, timeout=20)
    if r.status_code != 200:
        raise GoogleError(f"Token exchange failed: {r.text[:300]}")
    tok = r.json()
    email = ""
    if tok.get("id_token"):
        try:
            payload = tok["id_token"].split(".")[1]
            payload += "=" * (-len(payload) % 4)
            import json

            email = json.loads(base64.urlsafe_b64decode(payload)).get("email", "")
        except Exception:  # noqa: BLE001
            email = ""
    acc = db.scalar(select(IntegrationAccount).where(IntegrationAccount.user_id == user_id, IntegrationAccount.provider == "google"))
    if acc is None:
        acc = IntegrationAccount(user_id=user_id, provider="google")
        db.add(acc)
    if tok.get("refresh_token"):
        acc.secret_enc = encrypt(tok["refresh_token"])
    acc.account_email = email or acc.account_email
    acc.scopes = tok.get("scope", "")
    acc.status = "connected"
    acc.last_error = ""
    db.commit()
    _token_cache[acc.id] = (tok["access_token"], time.time() + int(tok.get("expires_in", 3600)) - 60)
    return acc


def access_token(db: Session, acc: IntegrationAccount) -> str:
    hit = _token_cache.get(acc.id)
    if hit and hit[1] > time.time():
        return hit[0]
    rt = decrypt(acc.secret_enc) if acc.secret_enc else ""
    if not rt:
        raise GoogleError("Google account is not connected (no refresh token). Reconnect it in Integrations.")
    r = httpx.post(TOKEN_URL, data={"client_id": get_setting("google_client_id"), "client_secret": get_setting("google_client_secret"),
                                    "refresh_token": rt, "grant_type": "refresh_token"}, timeout=20)
    if r.status_code != 200:
        acc.status = "error"
        acc.last_error = f"Token refresh failed ({r.status_code}): {r.text[:200]}"
        db.commit()
        raise GoogleError(acc.last_error)
    tok = r.json()
    _token_cache[acc.id] = (tok["access_token"], time.time() + int(tok.get("expires_in", 3600)) - 60)
    return tok["access_token"]


def google_account(db: Session, user_id: int) -> IntegrationAccount | None:
    return db.scalar(select(IntegrationAccount).where(IntegrationAccount.user_id == user_id, IntegrationAccount.provider == "google", IntegrationAccount.status != "revoked"))


def has_scope(acc: IntegrationAccount | None, scope: str) -> bool:
    return bool(acc and scope in (acc.scopes or ""))


def api(db: Session, acc: IntegrationAccount, method: str, url: str, **kw) -> dict:
    tok = access_token(db, acc)
    r = httpx.request(method, url, headers={"Authorization": f"Bearer {tok}"}, timeout=30, **kw)
    if r.status_code == 401:
        _token_cache.pop(acc.id, None)
        tok = access_token(db, acc)
        r = httpx.request(method, url, headers={"Authorization": f"Bearer {tok}"}, timeout=30, **kw)
    if r.status_code >= 400:
        raise GoogleError(f"Google API {r.status_code}: {r.text[:300]}")
    return r.json() if r.content else {}


# ---------------------------------------------------------------------------
# Gmail (read-only)
# ---------------------------------------------------------------------------
def gmail_list(db: Session, acc: IntegrationAccount, query: str, max_results: int = 100) -> list[str]:
    ids, page = [], None
    while len(ids) < max_results:
        params = {"q": query, "maxResults": min(100, max_results - len(ids))}
        if page:
            params["pageToken"] = page
        data = api(db, acc, "GET", "https://gmail.googleapis.com/gmail/v1/users/me/messages", params=params)
        ids += [m["id"] for m in data.get("messages", [])]
        page = data.get("nextPageToken")
        if not page:
            break
    return ids


def _walk(part: dict, out: dict) -> None:
    mt = part.get("mimeType", "")
    data = (part.get("body") or {}).get("data")
    if data and mt in ("text/plain", "text/html"):
        txt = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")
        out.setdefault(mt, txt)
    for p in part.get("parts") or []:
        _walk(p, out)


def gmail_get(db: Session, acc: IntegrationAccount, mid: str) -> dict:
    m = api(db, acc, "GET", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}", params={"format": "full"})
    headers = {h["name"].lower(): h["value"] for h in (m.get("payload") or {}).get("headers", [])}
    bodies: dict = {}
    _walk(m.get("payload") or {}, bodies)
    return {
        "id": mid, "thread_id": m.get("threadId", ""), "subject": headers.get("subject", ""), "sender": headers.get("from", ""),
        "received_at": datetime.utcfromtimestamp(int(m.get("internalDate", "0")) / 1000), "text": bodies.get("text/plain", ""),
        "html": bodies.get("text/html", ""), "snippet": m.get("snippet", ""),
    }
