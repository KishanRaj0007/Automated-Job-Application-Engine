"""Health monitoring (broken sources, expired links, failed applications / resume
uploads) and the resource advisor that tunes the system to the free quotas."""
from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..config import settings
from ..db import SessionLocal, engine, utcnow
from ..models import (
    ApplicationAttempt, AutomationSettings, Company, IntegrationAccount, Job, LLMUsage, ResumeVersion, SourceState, Task, User, UserJob,
)
from .settings_store import get_setting

EXPIRED_HINTS = ("no longer accepting", "position has been filled", "job not found", "this job is closed", "no longer available", "job has expired", "posting has closed")


def check_links(limit: int = 40) -> dict:
    """Re-check apply links of jobs that users still care about."""
    out = {"checked": 0, "expired": 0}
    with SessionLocal() as db:
        jobs = db.scalars(select(Job).join(UserJob, UserJob.job_id == Job.id).where(
            Job.is_active.is_(True), UserJob.status.in_(["discovered", "shortlisted", "ready"]), UserJob.hidden.is_(False)).order_by(Job.last_seen_at).limit(limit)).all()
        seen = set()
        for j in jobs:
            if j.id in seen or not j.apply_url or "linkedin.com" in j.apply_url:
                continue
            seen.add(j.id)
            try:
                r = httpx.get(j.apply_url, timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0 (Venator link checker)"})
                out["checked"] += 1
                body = r.text[:20000].lower() if r.status_code == 200 else ""
                if r.status_code in (404, 410) or any(h in body for h in EXPIRED_HINTS):
                    j.link_status = "expired"
                    j.is_active = False
                    j.closed_at = utcnow()
                    out["expired"] += 1
                else:
                    j.link_status = "ok"
            except httpx.HTTPError:
                j.link_status = "unknown"
        db.commit()
    return out


def db_size_mb(db: Session) -> float | None:
    try:
        if settings.is_sqlite:
            path = engine.url.database
            import os

            return round(sum(os.path.getsize(p) for p in (path, path + "-wal") if p and os.path.exists(p)) / 1e6, 1)
        return round((db.execute(text("select pg_database_size(current_database())")).scalar() or 0) / 1e6, 1)
    except Exception:  # noqa: BLE001
        return None


def health_report(db: Session, user_id: int | None = None) -> dict:
    now = utcnow()
    since = now - timedelta(days=7)
    srcs = db.scalars(select(SourceState)).all()
    broken_sources = [{"name": s.name, "failures": s.consecutive_failures, "error": s.last_error[:200]} for s in srcs if s.enabled and s.consecutive_failures >= 2]
    broken_companies = [{"name": c.name, "ats": c.ats, "failures": c.consecutive_failures, "error": c.last_error[:200]} for c in db.scalars(select(Company).where(Company.monitored.is_(True), Company.consecutive_failures >= 2)).all()]
    aq = select(ApplicationAttempt).where(ApplicationAttempt.created_at >= since, ApplicationAttempt.status.in_(["failed", "needs_action", "waiting_input"]))
    if user_id:
        aq = aq.where(ApplicationAttempt.user_id == user_id)
    failed = db.scalars(aq.order_by(ApplicationAttempt.id.desc()).limit(30)).all()
    rq = select(ResumeVersion).where(ResumeVersion.created_at >= since, ResumeVersion.status == "failed")
    if user_id:
        rq = rq.where(ResumeVersion.user_id == user_id)
    bad_resumes = db.scalars(rq.limit(20)).all()
    eq = select(Job).join(UserJob, UserJob.job_id == Job.id).where(Job.link_status == "expired", UserJob.status.in_(["shortlisted", "ready"]))
    if user_id:
        eq = eq.where(UserJob.user_id == user_id)
    expired = db.scalars(eq.limit(30)).all()
    iq = select(IntegrationAccount).where(IntegrationAccount.status == "error")
    if user_id:
        iq = iq.where(IntegrationAccount.user_id == user_id)
    failed_tasks = db.scalar(select(func.count()).select_from(Task).where(Task.status == "failed", Task.finished_at >= since)) or 0
    return {
        "broken_sources": broken_sources, "broken_company_boards": broken_companies,
        "failed_applications": [{"id": a.id, "user_job_id": a.user_job_id, "status": a.status, "error": a.error[:300], "adapter": a.adapter, "at": a.created_at.isoformat()} for a in failed],
        "failed_resumes": [{"id": r.id, "label": r.label, "error": r.error[:300]} for r in bad_resumes],
        "expired_links": [{"id": j.id, "title": j.title, "company": j.company_name} for j in expired],
        "integration_errors": [{"provider": i.provider, "error": i.last_error[:300]} for i in db.scalars(iq).all()],
        "failed_tasks_7d": failed_tasks,
    }


# ---------------------------------------------------------------------------
# Resource advisor
# ---------------------------------------------------------------------------
def advisor(db: Session, user_id: int | None = None) -> dict:
    from .apply.browser import browser_available
    from .apply.limits import limit_status
    from .llm.client import providers, remaining_budget, usage_today
    from .resume.compiler import latex_available
    from .scheduler.worker import worker_state

    recs: list[dict] = []
    provs = providers()
    used = usage_today()
    llm = []
    total_left = remaining_budget()
    for p in provs:
        u = used.get(p.name, {})
        llm.append({"provider": p.name, "model": p.model, "used_today": u.get("requests", 0), "errors": u.get("errors", 0), "budget": p.rpd,
                    "remaining": max(0, p.rpd - u.get("requests", 0)), "rate_limited_until": u["rate_limited_until"].isoformat() if u.get("rate_limited_until") else None})
    if not provs:
        recs.append({"level": "info", "title": "No AI provider configured – running on rules only",
                     "detail": "Everything works without AI. Adding a free Google AI Studio (Gemini) or Groq key improves JD analysis, bullet polishing and answers to open questions.",
                     "action": "Admin → Settings → AI providers"})
    users = db.scalar(select(func.count()).select_from(User).where(User.is_active.is_(True))) or 1
    daily_ai_need = users * 25
    if provs and total_left < daily_ai_need * 0.3:
        recs.append({"level": "warning", "title": "AI quota nearly used up today",
                     "detail": f"{total_left} AI requests left across providers. The system automatically falls back to rules; add another free provider (Groq/OpenRouter) to spread load.", "action": "Admin → Settings"})
    size = db_size_mb(db)
    limit_mb = float(get_setting("db_size_limit_mb") or settings.db_size_limit_mb)
    if size is not None and size > limit_mb * 0.75:
        recs.append({"level": "critical" if size > limit_mb * 0.9 else "warning", "title": f"Database at {size:.0f} MB of {limit_mb:.0f} MB",
                     "detail": "Lower 'job retention days' (Admin → Settings) or set STORAGE=local for resume PDFs.", "action": "Admin → Settings → job_retention_days"})
    w = worker_state()
    if not w["running"]:
        recs.append({"level": "warning", "title": "Background worker not running in this process",
                     "detail": "Hunts, e-mail sync and applications only run when a worker is alive. Start one with `python -m app.worker` or set RUN_WORKER=true. On free hosts that sleep, point a free cron pinger at /api/system/tick.", "action": ""})
    if not latex_available():
        recs.append({"level": "critical", "title": "LaTeX (pdflatex) not installed", "detail": "Resume generation needs TeX Live. Use the provided Docker image.", "action": ""})
    ok_b, why = browser_available()
    if not ok_b:
        recs.append({"level": "warning", "title": "Browser automation unavailable", "detail": f"{why}. Auto-apply will fall back to assisted mode.", "action": ""})
    linkedin = db.get(SourceState, "linkedin")
    if linkedin and linkedin.enabled and linkedin.consecutive_failures >= 2:
        recs.append({"level": "info", "title": "LinkedIn is rate-limiting this server",
                     "detail": "Datacenter IPs get HTTP 429. Turn on LinkedIn job-alert e-mails instead (compliant and reliable), or run the worker on a home PC.", "action": "Admin → Sources"})
    per_user = []
    uq = select(User).where(User.is_active.is_(True))
    if user_id:
        uq = uq.where(User.id == user_id)
    for u in db.scalars(uq).all():
        a = db.get(AutomationSettings, u.id)
        if not a:
            continue
        lim = limit_status(db, u.id)
        week_ago = utcnow() - timedelta(days=7)
        recommended = db.scalar(select(func.count()).select_from(UserJob).where(UserJob.user_id == u.id, UserJob.recommendation == "apply", UserJob.matched_at >= week_ago)) or 0
        per_day_supply = recommended / 7
        item = {"user_id": u.id, "email": u.email, "daily_limit": a.daily_limit, "weekly_limit": a.weekly_limit, "good_matches_per_day": round(per_day_supply, 1), "limits": lim.as_dict()}
        if a.apply_enabled and per_day_supply < a.daily_limit * 0.5 and recommended >= 3:
            item["advice"] = (f"Only ~{per_day_supply:.0f} strong matches/day but the daily limit is {a.daily_limit}. Widen preferences (more domains, cities, "
                              "experience range) or lower the minimum match score slightly instead of raising limits.")
        elif a.apply_enabled and per_day_supply > a.daily_limit * 1.5:
            item["advice"] = (f"~{per_day_supply:.0f} strong matches/day exceed your limit of {a.daily_limit}. Raise the minimum match score so the best ones are used, "
                              "or increase the limit if you can handle the follow-ups.")
        if a.apply_enabled and provs:
            ai_per_app = 2
            if a.daily_limit * ai_per_app > total_left + users * 10:
                item["ai_advice"] = f"At {a.daily_limit} applications/day the AI budget is tight – bullet polishing will fall back to rules for some resumes (still accurate, just less tuned)."
        per_user.append(item)
    return {"recommendations": recs, "llm": llm, "db_size_mb": size, "db_limit_mb": limit_mb, "worker": w, "users": per_user}
