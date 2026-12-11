"""Mailbox sync: fetch new application-related mail, classify it, attach it to the
right application, move the tracker forward, create calendar events, ingest
job-alert leads and notify about important events."""
from __future__ import annotations

import logging
import re
from datetime import timedelta

from bs4 import BeautifulSoup
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db import utcnow
from ...models import AutomationSettings, EmailMessage, IntegrationAccount, Job, StatusEvent, User, UserJob
from ...security import decrypt
from ..activity import log_activity
from ..discovery.normalize import norm_company, norm_title
from . import google as G
from . import imap as I
from .alerts import parse_alert
from .classifier import ai_classify, classify

log = logging.getLogger("venator.email")

STATUS_ORDER = ["discovered", "shortlisted", "ready", "applied", "awaiting", "assessment", "interview", "offered", "rejected", "archived"]
CATEGORY_STATUS = {"confirmation": "awaiting", "assessment": "assessment", "interview": "interview", "offer": "offered", "rejection": "rejected"}


def html_to_text(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "head"]):
        t.decompose()
    for a in soup.find_all("a", href=True):
        if a["href"].startswith("http") and a["href"] not in a.get_text():
            a.append(f" ({a['href']})")
    txt = soup.get_text("\n")
    return re.sub(r"\n\s*\n+", "\n\n", txt).strip()


def match_application(db: Session, user_id: int, company: str, role: str, sender: str, body: str) -> tuple[UserJob | None, float]:
    """Find the application an e-mail refers to."""
    ujs = db.scalars(select(UserJob).join(Job, Job.id == UserJob.job_id).where(
        UserJob.user_id == user_id, UserJob.status.in_(["ready", "applied", "awaiting", "assessment", "interview", "offered", "shortlisted"]))).all()
    if not ujs:
        return None, 0.0
    nc = norm_company(company) if company else ""
    _, _, domain = sender.partition("@")
    domain_core = re.sub(r"\.(com|in|io|co|ai|tech|org|net|dev|app)(\.[a-z]{2})?>?$", "", domain.lower().strip(">")).split(".")[-1] if domain else ""
    body_l = body[:5000].lower()
    best, best_s = None, 0.0
    for uj in ujs:
        j = uj.job
        jc = norm_company(j.company_name)
        s = 0.0
        if nc and jc:
            s = max(s, fuzz.token_set_ratio(nc, jc) / 100 * 0.75)
        if domain_core and jc and (domain_core == jc.replace(" ", "") or domain_core in jc.replace(" ", "")):
            s = max(s, 0.7)
        if jc and len(jc) >= 3 and re.search(r"\b" + re.escape(j.company_name.lower()) + r"\b", body_l):
            s = max(s, 0.55)
        if s >= 0.5:
            t = norm_title(role) if role else ""
            if t and fuzz.token_set_ratio(t, norm_title(j.title)) >= 80:
                s += 0.2
            elif norm_title(j.title) and norm_title(j.title) in body_l:
                s += 0.15
            if uj.applied_at:
                s += 0.05
        if s > best_s:
            best, best_s = uj, s
    return (best, best_s) if best_s >= 0.6 else (None, best_s)


def advance(db: Session, uj: UserJob, new_status: str, reason: str) -> bool:
    cur = uj.status
    if cur == new_status or cur == "archived":
        return False
    if new_status not in ("rejected", "offered") and cur in STATUS_ORDER and STATUS_ORDER.index(new_status) <= STATUS_ORDER.index(cur):
        return False
    if cur == "offered" and new_status == "rejected":
        return False
    uj.status = new_status
    if new_status in ("awaiting", "assessment", "interview", "offered", "rejected") and not uj.applied_at:
        uj.applied_at = utcnow()
        uj.applied_via = uj.applied_via or "manual"
    db.add(StatusEvent(user_id=uj.user_id, user_job_id=uj.id, from_status=cur, to_status=new_status, reason=reason[:300], source="email"))
    return True


def _fetch(db: Session, acc: IntegrationAccount, since) -> list[dict]:
    if acc.provider == "google":
        days = max(1, (utcnow() - since).days + 1)
        ids = G.gmail_list(db, acc, f"newer_than:{days}d {I.JOB_QUERY} -category:promotions -category:social", max_results=150)
        known = set(db.scalars(select(EmailMessage.provider_id).where(EmailMessage.user_id == acc.user_id, EmailMessage.provider_id.in_(ids))).all()) if ids else set()
        return [G.gmail_get(db, acc, i) for i in ids if i not in known]
    cfg = acc.config or {}
    return I.fetch(cfg.get("host", "imap.gmail.com"), int(cfg.get("port", 993)), acc.account_email, decrypt(acc.secret_enc), since)


def sync_user(db: Session, user_id: int, days_back: int = 21) -> dict:
    from ..calendar.service import create_event
    from ..discovery.runner import ingest_for_user
    from ..notify.service import notify

    a = db.get(AutomationSettings, user_id)
    accs = db.scalars(select(IntegrationAccount).where(IntegrationAccount.user_id == user_id, IntegrationAccount.status != "revoked")).all()
    # prefer IMAP if both exist; Google account is used for mail only if it has the Gmail scope
    mail_accs = [x for x in accs if x.provider == "imap"] or [x for x in accs if x.provider == "google" and G.has_scope(x, G.SCOPE_GMAIL)]
    if not mail_accs:
        return {"skipped": "no mailbox connected"}
    user = db.get(User, user_id)
    stats = {"fetched": 0, "stored": 0, "updated": 0, "events": 0, "alerts": 0, "leads": 0}
    for acc in mail_accs:
        since = acc.last_sync_at - timedelta(hours=2) if acc.last_sync_at else utcnow() - timedelta(days=days_back)
        try:
            msgs = _fetch(db, acc, since)
        except Exception as e:  # noqa: BLE001
            acc.status = "error"
            acc.last_error = str(e)[:1000]
            db.commit()
            log_activity("email", "sync_failed", f"Mailbox sync failed: {e}", user_id=user_id, level="error")
            continue
        stats["fetched"] += len(msgs)
        leads = []
        for m in sorted(msgs, key=lambda x: x["received_at"]):
            if db.scalar(select(EmailMessage.id).where(EmailMessage.user_id == user_id, EmailMessage.provider_id == m["id"])):
                continue
            body = m["text"] or html_to_text(m["html"])
            c = classify(m["subject"], body, m["sender"], m["received_at"], user.timezone if user else "Asia/Kolkata")
            method = "rules"
            if c.category in ("other", "update") and c.confidence < 0.6 and re.search(r"applica|candida|interview|recruit|hiring", f"{m['subject']} {body[:1500]}", re.I):
                ai = ai_classify(m["subject"], body, m["sender"])
                if ai:
                    c.category = ai["category"]
                    c.company = c.company or ai.get("company") or ""
                    c.role = c.role or ai.get("role") or ""
                    c.confidence = 0.7
                    method = "llm"
            if c.category == "other":
                continue  # not job-related: never stored
            if c.category == "job_alert":
                stats["alerts"] += 1
                leads += parse_alert(m["html"], m["text"], m["sender"], m["received_at"])
                em = EmailMessage(user_id=user_id, provider_id=m["id"][:300], thread_id=m.get("thread_id", "")[:300], sender=m["sender"][:500],
                                  subject=m["subject"][:1000], snippet=body[:300], body="", received_at=m["received_at"], category="job_alert", confidence=c.confidence, method=method)
                db.add(em)
                db.commit()
                continue
            uj, conf = match_application(db, user_id, c.company, c.role, m["sender"], body)
            em = EmailMessage(user_id=user_id, provider_id=m["id"][:300], thread_id=m.get("thread_id", "")[:300], sender=m["sender"][:500],
                              subject=m["subject"][:1000], snippet=body[:300], body=body[:20000], received_at=m["received_at"],
                              category=c.category, confidence=c.confidence, user_job_id=uj.id if uj else None, extracted=c.as_dict() | {"match_confidence": round(conf, 2)}, method=method)
            db.add(em)
            db.flush()
            stats["stored"] += 1
            label = f"{uj.job.company_name} – {uj.job.title}" if uj else (c.company or m["sender"])
            if uj:
                uj.last_email_at = m["received_at"]
                new = CATEGORY_STATUS.get(c.category)
                if new and advance(db, uj, new, f"E-mail: {m['subject'][:200]}"):
                    stats["updated"] += 1
            db.commit()
            # calendar + notifications for important events
            if c.category in ("interview", "assessment") and (c.when or c.deadline) and (a is None or a.calendar_enabled):
                start = c.when or c.deadline
                links = c.meeting_links + c.assessment_links + c.scheduling_links
                desc = f"{m['subject']}\nFrom: {m['sender']}\n" + ("\n".join(links) + "\n\n" if links else "\n") + body[:1500]
                kind = c.category if c.when else "deadline"
                title = f"{'Interview' if c.category == 'interview' else 'Online assessment'}{' deadline' if kind == 'deadline' else ''}: {label}"
                create_event(db, user_id, kind, title, start, desc, (c.meeting_links[:1] or [""])[0], user_job_id=uj.id if uj else None, email_id=em.id)
                stats["events"] += 1
            if c.category in ("interview", "assessment", "offer", "doc_request") or (c.category == "rejection"):
                ttl = {"interview": "Interview invitation", "assessment": "Assessment received", "offer": "Offer received 🎉", "doc_request": "Documents requested", "rejection": "Application update"}[c.category]
                extra = ""
                if c.category in ("interview", "assessment") and not (c.when or c.deadline):
                    extra = " – no date found; use the scheduling link in the e-mail" if c.scheduling_links else " – check the e-mail for the date"
                notify(db, user_id, {"doc_request": "documents", "rejection": "rejected"}.get(c.category, c.category), f"{ttl}: {label}", (m["subject"] + extra)[:400],
                       link=f"/tracker?job={uj.id}" if uj else "/emails", severity={"offer": "success", "rejection": "info", "doc_request": "warning"}.get(c.category, "warning"))
            log_activity("email", c.category, f"{c.category.replace('_', ' ').title()}: {m['subject'][:120]}" + (f" → {label}" if uj else " (no matching application)"), user_id=user_id, data={"email_id": em.id})
        acc.last_sync_at = utcnow()
        acc.status = "connected"
        acc.last_error = ""
        db.commit()
        if leads and (a is None or a.discovery_enabled):
            r = ingest_for_user(db, user_id, leads)
            stats["leads"] += len(leads)
            stats["lead_matches"] = r.get("matched", 0)
    if a:
        a.last_email_sync_at = utcnow()
        db.commit()
    log_activity("email", "synced", f"Mailbox synced: {stats['stored']} application e-mails, {stats['updated']} status updates, {stats['alerts']} job alerts ({stats['leads']} leads)", user_id=user_id, data=stats)
    return stats
