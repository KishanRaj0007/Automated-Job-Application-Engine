"""Notifications: in-app (always), Web Push to installed PWA/browsers (free, VAPID)
and e-mail via any SMTP account (optional). Only important events are pushed."""
from __future__ import annotations

import base64
import json
import logging
import smtplib
import ssl
from email.message import EmailMessage as MimeMessage

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AutomationSettings, Notification, PushSubscription, User
from ..settings_store import get_setting, set_setting

log = logging.getLogger("venator.notify")

# type -> default channels
DEFAULT_PREFS = {
    "interview": {"push": True, "email": True},
    "assessment": {"push": True, "email": True},
    "offer": {"push": True, "email": True},
    "rejection": {"push": False, "email": False},
    "action_needed": {"push": True, "email": False},
    "calendar": {"push": True, "email": False},
    "reminder": {"push": True, "email": True},
    "applied": {"push": False, "email": False},
    "digest": {"push": True, "email": True},
    "health": {"push": True, "email": False},
    "documents": {"push": True, "email": True},
    "system": {"push": False, "email": False},
}
TYPE_GROUP = {"applied": "applied", "action_needed": "action_needed", "interview": "interview", "assessment": "assessment", "offer": "offer",
              "rejected": "rejection", "rejection": "rejection", "calendar": "calendar", "reminder": "reminder", "digest": "digest",
              "health": "health", "doc_request": "documents", "documents": "documents"}


def prefs_for(db: Session, user_id: int) -> dict:
    a = db.get(AutomationSettings, user_id)
    custom = (a.notify if a else {}) or {}
    out = {k: dict(v) for k, v in DEFAULT_PREFS.items()}
    for k, v in custom.items():
        if k in out and isinstance(v, dict):
            out[k].update({kk: bool(vv) for kk, vv in v.items() if kk in ("push", "email")})
    return out


# ---------------------------------------------------------------------------
# VAPID keys (generated once, stored in system settings)
# ---------------------------------------------------------------------------
def vapid_keys() -> tuple[str, str]:
    pub, priv = get_setting("vapid_public_key"), get_setting("vapid_private_key")
    if pub and priv:
        return pub, priv
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid01

    v = Vapid01()
    v.generate_keys()
    raw_pub = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    pub = base64.urlsafe_b64encode(raw_pub).decode().rstrip("=")
    priv_pem = v.private_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    from ...db import SessionLocal

    with SessionLocal() as db:
        set_setting(db, "vapid_public_key", pub)
        set_setting(db, "vapid_private_key", priv_pem)
    return pub, priv_pem


def send_push(db: Session, user_id: int, title: str, body: str, link: str) -> int:
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)).all()
    if not subs:
        return 0
    try:
        from py_vapid import Vapid01
        from pywebpush import WebPushException, webpush
    except ImportError:
        return 0
    _, priv = vapid_keys()
    vapid = Vapid01.from_pem(priv.encode())
    sent = 0
    payload = json.dumps({"title": title, "body": body[:300], "url": link or "/app"})
    contact = get_setting("smtp_from") or "mailto:admin@localhost"
    if not str(contact).startswith("mailto:"):
        contact = "mailto:" + str(contact).split("<")[-1].strip(">").strip()
    for s in subs:
        try:
            webpush(subscription_info={"endpoint": s.endpoint, "keys": s.keys}, data=payload, vapid_private_key=vapid, vapid_claims={"sub": contact}, ttl=86400)
            sent += 1
        except WebPushException as e:  # noqa: PERF203
            status = getattr(getattr(e, "response", None), "status_code", 0)
            if status in (404, 410):
                db.delete(s)  # subscription expired
            log.info("push failed: %s", e)
        except Exception as e:  # noqa: BLE001
            log.info("push failed: %s", e)
    return sent


# ---------------------------------------------------------------------------
# E-mail (SMTP)
# ---------------------------------------------------------------------------
def smtp_configured() -> bool:
    return bool(get_setting("smtp_host") and get_setting("smtp_from"))


def send_email(to: str, subject: str, text: str, html: str | None = None) -> bool:
    if not smtp_configured():
        return False
    msg = MimeMessage()
    msg["From"] = get_setting("smtp_from")
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    host = get_setting("smtp_host")
    port = int(get_setting("smtp_port") or 587)
    user, pw = get_setting("smtp_user"), get_setting("smtp_password")
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20) as s:
                if user:
                    s.login(user, pw)
                s.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=20) as s:
                if str(get_setting("smtp_tls") if get_setting("smtp_tls") is not None else True).lower() not in ("false", "0", "no"):
                    s.starttls(context=ssl.create_default_context())
                if user:
                    s.login(user, pw)
                s.send_message(msg)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("SMTP send failed: %s", e)
        return False


def _email_html(title: str, body: str, link: str) -> str:
    base = (get_setting("public_url") or "").rstrip("/")
    url = f"{base}{link}" if link.startswith("/") and base else link
    btn = f'<p><a href="{url}" style="background:#e11d2e;color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none">Open Venator</a></p>' if url else ""
    return (f'<div style="font-family:Inter,Arial,sans-serif;background:#0a0a0b;color:#eee;padding:24px">'
            f'<div style="max-width:560px;margin:auto;background:#141416;border:1px solid #2a0d10;border-radius:14px;padding:24px">'
            f'<div style="color:#e11d2e;font-weight:800;letter-spacing:2px">VENATOR</div><h2 style="color:#fff">{title}</h2>'
            f'<p style="color:#bbb;white-space:pre-wrap">{body}</p>{btn}</div></div>')


# ---------------------------------------------------------------------------
def notify(db: Session, user_id: int, type_: str, title: str, body: str = "", link: str = "", severity: str = "info", force_channels: dict | None = None) -> Notification:
    n = Notification(user_id=user_id, type=type_, title=title[:300], body=body[:4000], link=link[:500], severity=severity)
    db.add(n)
    db.flush()
    group = TYPE_GROUP.get(type_, "system")
    p = (force_channels or prefs_for(db, user_id).get(group) or {"push": False, "email": False})
    delivered = {}
    if p.get("push"):
        delivered["push"] = send_push(db, user_id, title, body, link)
    if p.get("email"):
        u = db.get(User, user_id)
        if u:
            delivered["email"] = send_email(u.email, f"[Venator] {title}", f"{body}\n\n{link}", _email_html(title, body, link))
    n.delivered = delivered
    db.commit()
    return n
