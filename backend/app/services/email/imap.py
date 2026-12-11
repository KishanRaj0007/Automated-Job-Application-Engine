"""IMAP access (Gmail with an App Password, Outlook, Zoho, …). Read-only:
mailbox opened with EXAMINE, nothing is changed or deleted."""
from __future__ import annotations

import email
import imaplib
import re
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime

JOB_QUERY = ("(application OR applying OR applied OR interview OR assessment OR offer OR candidate OR candidacy OR recruiter OR recruiting "
             "OR hiring OR \"job alert\" OR \"jobs for you\" OR internship OR hackerrank OR shortlisted OR unfortunately)")


def _dec(v: str | None) -> str:
    if not v:
        return ""
    try:
        return str(make_header(decode_header(v)))
    except Exception:  # noqa: BLE001
        return v


def _bodies(msg) -> tuple[str, str]:
    text = html = ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ct = part.get_content_type()
        if part.get("Content-Disposition", "").lower().startswith("attachment"):
            continue
        if ct in ("text/plain", "text/html"):
            try:
                payload = part.get_payload(decode=True) or b""
                s = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
            except Exception:  # noqa: BLE001
                continue
            if ct == "text/plain" and not text:
                text = s
            elif ct == "text/html" and not html:
                html = s
    return text, html


def fetch(host: str, port: int, user: str, password: str, since: datetime, max_messages: int = 200) -> list[dict]:
    out: list[dict] = []
    conn = imaplib.IMAP4_SSL(host, port, timeout=40)
    try:
        conn.login(user, password)
        gmail = "gmail" in host or "googlemail" in host
        mailbox = '"[Gmail]/All Mail"' if gmail else "INBOX"
        typ, _ = conn.select(mailbox, readonly=True)
        if typ != "OK":
            conn.select("INBOX", readonly=True)
        days = max(1, (datetime.utcnow() - since).days + 1)
        if gmail:
            typ, data = conn.uid("search", None, "X-GM-RAW", f'"newer_than:{days}d {JOB_QUERY} -category:promotions -category:social"')
            if typ != "OK":
                typ, data = conn.uid("search", None, "SINCE", (since - timedelta(days=1)).strftime("%d-%b-%Y"))
        else:
            typ, data = conn.uid("search", None, "SINCE", (since - timedelta(days=1)).strftime("%d-%b-%Y"))
        uids = (data[0] or b"").split() if typ == "OK" else []
        for uid in uids[-max_messages:]:
            typ, msgdata = conn.uid("fetch", uid, "(BODY.PEEK[] X-GM-THRID)" if gmail else "(BODY.PEEK[])")
            if typ != "OK" or not msgdata or not isinstance(msgdata[0], tuple):
                continue
            raw = msgdata[0][1]
            meta = msgdata[0][0].decode(errors="ignore")
            msg = email.message_from_bytes(raw)
            try:
                dt = parsedate_to_datetime(msg.get("Date"))
                received = dt.astimezone(tz=None).utctimetuple()
                received = datetime(*received[:6])
            except Exception:  # noqa: BLE001
                received = datetime.utcnow()
            if received < since - timedelta(days=1):
                continue
            text, html = _bodies(msg)
            thr = re.search(r"X-GM-THRID (\d+)", meta)
            out.append({
                "id": (msg.get("Message-ID") or f"uid-{uid.decode()}").strip()[:300], "thread_id": thr.group(1) if thr else "",
                "subject": _dec(msg.get("Subject")), "sender": _dec(msg.get("From")), "received_at": received,
                "text": text, "html": html, "snippet": "",
            })
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass
    return out


def test_login(host: str, port: int, user: str, password: str) -> str:
    conn = imaplib.IMAP4_SSL(host, port, timeout=30)
    try:
        conn.login(user, password)
        return "ok"
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass
