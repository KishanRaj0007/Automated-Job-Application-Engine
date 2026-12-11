"""Mailbox + Google Calendar connections."""
from __future__ import annotations

import hmac
import time
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import get_current_user, get_optional_user
from ..models import IntegrationAccount, User
from ..security import encrypt
from ..services.activity import log_activity
from ..services.email import google as G
from ..services.scheduler.queue import enqueue
from .common import iso

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


def acc_out(a: IntegrationAccount) -> dict:
    return {"id": a.id, "provider": a.provider, "account_email": a.account_email, "status": a.status, "last_error": a.last_error, "last_sync_at": iso(a.last_sync_at),
            "scopes": {"calendar": G.SCOPE_CAL in (a.scopes or ""), "gmail": G.SCOPE_GMAIL in (a.scopes or "")} if a.provider == "google" else {"mail": True},
            "config": {k: v for k, v in (a.config or {}).items() if k in ("host", "port")}}


@router.get("")
def list_integrations(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.settings_store import get_setting

    rows = db.scalars(select(IntegrationAccount).where(IntegrationAccount.user_id == user.id)).all()
    return {"accounts": [acc_out(a) for a in rows], "google_configured": G.configured(), "redirect_uri": G.redirect_uri() if get_setting("public_url") else "",
            "public_url_set": bool(get_setting("public_url")), "ics_url": f"/ics/{user.ics_token}.ics" if user.ics_token else None}


def _sign(data: str) -> str:
    return hmac.new(settings.secret_key.encode(), data.encode(), sha256).hexdigest()[:32]


@router.get("/google/start")
def google_start(gmail: bool = False, user: User = Depends(get_current_user)):
    if not G.configured():
        raise HTTPException(400, "Google OAuth is not configured. The admin must add a Google OAuth client id/secret (free) in Admin → Settings.")
    raw = f"{user.id}.{int(time.time())}.{1 if gmail else 0}"
    return {"url": G.auth_url(f"{raw}.{_sign(raw)}", gmail)}


@router.get("/google/callback")
def google_callback(state: str = "", code: str = "", error: str = "", db: Session = Depends(get_db), viewer: User | None = Depends(get_optional_user)):
    if error:
        return RedirectResponse(f"/app/integrations?google=error&reason={error[:60]}")
    try:
        uid, ts, gm, sig = state.split(".")
        raw = f"{uid}.{ts}.{gm}"
    except ValueError:
        raise HTTPException(400, "Bad state")
    if not hmac.compare_digest(sig, _sign(raw)) or time.time() - int(ts) > 900:
        raise HTTPException(400, "Expired or invalid state – start again")
    if viewer is not None and viewer.id != int(uid):
        raise HTTPException(403, "Signed in as a different user")
    try:
        acc = G.exchange_code(db, int(uid), code)
    except G.GoogleError as e:
        return RedirectResponse(f"/app/integrations?google=error&reason={str(e)[:80]}")
    log_activity("integrations", "google_connected", f"Google connected ({acc.account_email}); scopes: {acc.scopes}", user_id=int(uid))
    enqueue(db, "calendar_push", {}, user_id=int(uid), priority=3, dedupe_key=f"calpush:{uid}")
    if G.SCOPE_GMAIL in (acc.scopes or ""):
        enqueue(db, "email_sync", {}, user_id=int(uid), priority=2, dedupe_key=f"email:{uid}")
    db.commit()
    return RedirectResponse("/app/integrations?google=connected")


class ImapIn(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=4, max_length=200)
    host: str = "imap.gmail.com"
    port: int = 993


@router.post("/imap")
def connect_imap(body: ImapIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.email.imap import test_login

    try:
        test_login(body.host, body.port, body.email, body.password.replace(" ", "") if "gmail" in body.host else body.password)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Login failed: {e}. For Gmail use an App Password (Google Account → Security → 2-Step Verification → App passwords).")
    acc = db.scalar(select(IntegrationAccount).where(IntegrationAccount.user_id == user.id, IntegrationAccount.provider == "imap"))
    if acc is None:
        acc = IntegrationAccount(user_id=user.id, provider="imap")
        db.add(acc)
    acc.account_email = body.email
    acc.secret_enc = encrypt(body.password.replace(" ", "") if "gmail" in body.host else body.password)
    acc.config = {"host": body.host, "port": body.port}
    acc.status, acc.last_error = "connected", ""
    db.commit()
    enqueue(db, "email_sync", {}, user_id=user.id, priority=2, dedupe_key=f"email:{user.id}")
    db.commit()
    log_activity("integrations", "imap_connected", f"Mailbox connected via IMAP ({body.email})", user_id=user.id)
    return acc_out(acc)


@router.post("/sync")
def sync_now(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = enqueue(db, "email_sync", {}, user_id=user.id, priority=1, dedupe_key=f"email:{user.id}")
    db.commit()
    return {"queued": bool(t)}


@router.delete("/{aid}")
def disconnect(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = db.get(IntegrationAccount, aid)
    if not acc or acc.user_id != user.id:
        raise HTTPException(404, "Not found")
    if acc.provider == "google" and acc.secret_enc:
        import httpx

        from ..security import decrypt

        try:
            httpx.post("https://oauth2.googleapis.com/revoke", params={"token": decrypt(acc.secret_enc)}, timeout=10)
        except Exception:  # noqa: BLE001
            pass
    db.delete(acc)
    db.commit()
    log_activity("integrations", "disconnected", f"{acc.provider} disconnected", user_id=user.id)
    return {"ok": True}
