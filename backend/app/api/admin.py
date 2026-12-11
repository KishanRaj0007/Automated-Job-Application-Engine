"""Super-admin panel: users, invites, limits, system settings, job sources,
company boards, background tasks, logs, health, AI providers."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..deps import get_admin_user
from ..models import (
    ActivityLog, ApplicationAttempt, AuthSession, AutomationSettings, Company, Invite, Job, LLMUsage, ResumeVersion, SourceState, Task, User, UserJob,
)
from ..security import hash_password, new_token, validate_password_strength
from ..services.activity import log_activity
from ..services.apply.limits import limit_status
from ..services.discovery.feeds import SOURCES
from ..services.health import advisor, db_size_mb, health_report
from ..services.scheduler.queue import enqueue
from ..services.settings_store import SETTING_DEFS, clear_cache, public_settings_view, set_setting
from .common import iso

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
def overview(admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    now = utcnow()
    def cnt(model, *w):
        return db.scalar(select(func.count()).select_from(model).where(*w)) or 0
    return {
        "users": cnt(User), "active_users": cnt(User, User.is_active.is_(True)), "jobs": cnt(Job), "active_jobs": cnt(Job, Job.is_active.is_(True)),
        "jobs_24h": cnt(Job, Job.first_seen_at >= now - timedelta(hours=24)), "applications_24h": cnt(ApplicationAttempt, ApplicationAttempt.status == "submitted", ApplicationAttempt.finished_at >= now - timedelta(hours=24)),
        "applications_total": cnt(ApplicationAttempt, ApplicationAttempt.status == "submitted"), "resumes": cnt(ResumeVersion),
        "tasks_queued": cnt(Task, Task.status == "queued"), "tasks_running": cnt(Task, Task.status == "running"), "tasks_failed_24h": cnt(Task, Task.status == "failed", Task.finished_at >= now - timedelta(hours=24)),
        "errors_24h": cnt(ActivityLog, ActivityLog.level == "error", ActivityLog.created_at >= now - timedelta(hours=24)), "db_size_mb": db_size_mb(db),
        "companies_monitored": cnt(Company, Company.monitored.is_(True)),
    }


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
def admin_user_out(db: Session, u: User) -> dict:
    a = db.get(AutomationSettings, u.id)
    return {"id": u.id, "email": u.email, "name": u.name, "is_admin": u.is_admin, "is_active": u.is_active, "timezone": u.timezone, "created_at": iso(u.created_at),
            "last_login_at": iso(u.last_login_at), "limits": limit_status(db, u.id).as_dict() if a else None,
            "automation": {"discovery": a.discovery_enabled, "apply": a.apply_enabled, "email": a.email_enabled, "mode": a.apply_mode, "daily_limit": a.daily_limit,
                           "weekly_limit": a.weekly_limit, "overrides": a.admin_overrides or {}, "last_hunt_at": iso(a.last_hunt_at)} if a else None,
            "jobs": db.scalar(select(func.count()).select_from(UserJob).where(UserJob.user_id == u.id)) or 0,
            "applied": db.scalar(select(func.count()).select_from(UserJob).where(UserJob.user_id == u.id, UserJob.applied_at.is_not(None))) or 0}


@router.get("/users")
def users(admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    return [admin_user_out(db, u) for u in db.scalars(select(User).order_by(User.id)).all()]


class NewUserIn(BaseModel):
    email: EmailStr
    name: str = ""
    password: str = Field(min_length=8)
    is_admin: bool = False


@router.post("/users")
def create_user(body: NewUserIn, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    from .auth import _bootstrap_user

    if db.scalar(select(User.id).where(func.lower(User.email) == body.email.lower())):
        raise HTTPException(400, "E-mail already registered")
    err = validate_password_strength(body.password)
    if err:
        raise HTTPException(400, err)
    u = User(email=body.email.lower(), name=body.name or body.email.split("@")[0], password_hash=hash_password(body.password), is_admin=body.is_admin, ics_token=new_token(24), onboarding={})
    db.add(u)
    db.flush()
    _bootstrap_user(db, u)
    db.commit()
    log_activity("admin", "user_created", f"Admin created user {u.email}", user_id=admin.id)
    return admin_user_out(db, u)


class UserPatch(BaseModel):
    is_active: bool | None = None
    is_admin: bool | None = None
    name: str | None = None
    max_daily: int | None = Field(default=None, ge=0, le=500)
    max_weekly: int | None = Field(default=None, ge=0, le=2000)
    daily_limit: int | None = Field(default=None, ge=0, le=500)
    weekly_limit: int | None = Field(default=None, ge=0, le=2000)
    discovery_enabled: bool | None = None
    apply_enabled: bool | None = None
    email_enabled: bool | None = None
    apply_mode: str | None = None


@router.patch("/users/{uid}")
def patch_user(uid: int, body: UserPatch, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    if u.id == admin.id and (body.is_active is False or body.is_admin is False):
        raise HTTPException(400, "You cannot disable or demote yourself")
    if body.is_active is not None:
        u.is_active = body.is_active
        if not body.is_active:
            for s in db.scalars(select(AuthSession).where(AuthSession.user_id == u.id)).all():
                s.revoked = True
    if body.is_admin is not None:
        u.is_admin = body.is_admin
    if body.name is not None:
        u.name = body.name
    a = db.get(AutomationSettings, u.id)
    if a:
        ov = dict(a.admin_overrides or {})
        if body.max_daily is not None:
            ov["max_daily"] = body.max_daily or None
        if body.max_weekly is not None:
            ov["max_weekly"] = body.max_weekly or None
        a.admin_overrides = {k: v for k, v in ov.items() if v}
        for f in ("daily_limit", "weekly_limit", "discovery_enabled", "apply_enabled", "email_enabled", "apply_mode"):
            v = getattr(body, f)
            if v is not None:
                setattr(a, f, v)
    db.commit()
    log_activity("admin", "user_updated", f"Admin updated {u.email}: {body.model_dump(exclude_none=True)}", user_id=admin.id)
    return admin_user_out(db, u)


@router.post("/users/{uid}/reset-link")
def reset_link(uid: int, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    from ..services.settings_store import get_setting
    from .auth import create_reset_token

    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    tok = create_reset_token(db, u, hours=24)
    base = (get_setting("public_url") or "").rstrip("/")
    log_activity("admin", "reset_link", f"Admin generated a password reset link for {u.email}", user_id=admin.id)
    return {"link": f"{base}/reset-password?token={tok}", "expires_hours": 24}


@router.delete("/users/{uid}")
def delete_user(uid: int, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    if u.id == admin.id:
        raise HTTPException(400, "You cannot delete yourself")
    email = u.email
    db.delete(u)  # cascades to every row owned by the user
    db.commit()
    log_activity("admin", "user_deleted", f"Admin deleted user {email} and all their data", user_id=admin.id, level="warning")
    return {"ok": True}


@router.post("/users/{uid}/hunt")
def hunt_for(uid: int, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    t = enqueue(db, "hunt", {"force": True}, user_id=uid, priority=1, dedupe_key=f"hunt:{uid}", max_attempts=1)
    db.commit()
    return {"task_id": t.id if t else None}


# ---------------------------------------------------------------------------
# Invites
# ---------------------------------------------------------------------------
class InviteIn(BaseModel):
    email: str = ""
    days: int = Field(default=7, ge=1, le=90)


@router.get("/invites")
def invites(admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    return [{"id": i.id, "code": i.code, "email": i.email, "created_at": iso(i.created_at), "expires_at": iso(i.expires_at), "used_at": iso(i.used_at), "used_by": i.used_by}
            for i in db.scalars(select(Invite).order_by(Invite.id.desc())).all()]


@router.post("/invites")
def make_invite(body: InviteIn, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    i = Invite(code=new_token(9), email=body.email.strip().lower(), created_by=admin.id, expires_at=utcnow() + timedelta(days=body.days))
    db.add(i)
    db.commit()
    return {"id": i.id, "code": i.code, "email": i.email, "expires_at": iso(i.expires_at)}


@router.delete("/invites/{iid}")
def del_invite(iid: int, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    i = db.get(Invite, iid)
    if i:
        db.delete(i)
        db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@router.get("/settings")
def get_settings_view(admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    return public_settings_view(db)


class SettingsIn(BaseModel):
    values: dict


@router.put("/settings")
def put_settings(body: SettingsIn, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    changed = []
    for k, v in body.values.items():
        if k not in SETTING_DEFS:
            raise HTTPException(400, f"Unknown setting {k}")
        if SETTING_DEFS[k][1] and isinstance(v, str) and v.startswith("•" * 8):
            continue  # masked placeholder sent back unchanged
        set_setting(db, k, v)
        changed.append(k)
    clear_cache()
    log_activity("admin", "settings", f"Settings changed: {', '.join(changed)}", user_id=admin.id)
    return public_settings_view(db)


@router.post("/llm/test/{name}")
def llm_test(name: str, admin: User = Depends(get_admin_user)):
    from ..services.llm.client import test_provider

    return test_provider(name)


@router.get("/llm/usage")
def llm_usage(days: int = 14, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    since = (utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = db.scalars(select(LLMUsage).where(LLMUsage.day >= since).order_by(LLMUsage.day)).all()
    return [{"day": r.day, "provider": r.provider, "requests": r.requests, "errors": r.errors, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out} for r in rows]


# ---------------------------------------------------------------------------
# Sources + company boards
# ---------------------------------------------------------------------------
@router.get("/sources")
def sources(admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    from ..services.discovery.runner import ensure_sources

    ensure_sources(db)
    meta = {k: {kk: vv for kk, vv in v.items() if kk != "fn"} for k, v in SOURCES.items()}
    meta.update({"company_boards": {"label": "Company ATS boards (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee, Workday)", "kind": "boards"},
                 "careers_pages": {"label": "Company career pages (schema.org JobPosting)", "kind": "boards"},
                 "email_alerts": {"label": "Job-alert e-mails (LinkedIn, Naukri, Indeed, Internshala…)", "kind": "email"}})
    out = []
    for s in db.scalars(select(SourceState).order_by(SourceState.name)).all():
        out.append({"name": s.name, "enabled": s.enabled, "last_run_at": iso(s.last_run_at), "last_ok_at": iso(s.last_ok_at), "last_error": s.last_error[:400],
                    "consecutive_failures": s.consecutive_failures, "jobs_last_run": s.jobs_last_run, "total_jobs": s.total_jobs, **meta.get(s.name, {})})
    return out


class SourceIn(BaseModel):
    enabled: bool


@router.put("/sources/{name}")
def toggle_source(name: str, body: SourceIn, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    s = db.get(SourceState, name)
    if not s:
        raise HTTPException(404, "Unknown source")
    s.enabled = body.enabled
    if body.enabled:
        s.consecutive_failures = 0
    db.commit()
    log_activity("admin", "source", f"Source {name} {'enabled' if body.enabled else 'disabled'}", user_id=admin.id)
    return {"ok": True}


@router.get("/companies")
def companies(q: str = "", admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    qy = select(Company)
    if q:
        qy = qy.where(Company.name.ilike(f"%{q}%"))
    rows = db.scalars(qy.order_by(Company.monitored.desc(), Company.name).limit(500)).all()
    return [{"id": c.id, "name": c.name, "ats": c.ats, "ats_token": c.ats_token, "careers_url": c.careers_url, "monitored": c.monitored, "seeded": c.seeded,
             "last_ok_at": iso(c.last_ok_at), "last_error": c.last_error[:200], "consecutive_failures": c.consecutive_failures, "jobs_last_seen": c.jobs_last_seen} for c in rows]


class CompanyAdminIn(BaseModel):
    monitored: bool | None = None
    ats: str | None = None
    ats_token: str | None = None
    careers_url: str | None = None


@router.patch("/companies/{cid}")
def patch_company(cid: int, body: CompanyAdminIn, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    c = db.get(Company, cid)
    if not c:
        raise HTTPException(404, "Not found")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    if body.monitored:
        c.consecutive_failures = 0
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Tasks, logs, health
# ---------------------------------------------------------------------------
@router.get("/tasks")
def tasks(status: str = "", limit: int = Query(100, le=500), admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    from ..services.scheduler.worker import worker_state

    q = select(Task)
    if status:
        q = q.where(Task.status.in_(status.split(",")))
    rows = db.scalars(q.order_by(Task.id.desc()).limit(limit)).all()
    emails = dict(db.execute(select(User.id, User.email)).all())
    return {"worker": worker_state(), "tasks": [{"id": t.id, "type": t.type, "user": emails.get(t.user_id), "status": t.status, "priority": t.priority, "attempts": t.attempts,
                                                  "run_after": iso(t.run_after), "started_at": iso(t.started_at), "finished_at": iso(t.finished_at), "error": t.error[:600],
                                                  "result": t.result, "locked_by": t.locked_by, "created_at": iso(t.created_at)} for t in rows]}


@router.post("/tasks/{tid}/retry")
def retry_task(tid: int, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    t = db.get(Task, tid)
    if not t:
        raise HTTPException(404, "Not found")
    t.status, t.run_after, t.error, t.attempts = "queued", utcnow(), "", 0
    db.commit()
    return {"ok": True}


@router.post("/tasks/{tid}/cancel")
def cancel_task(tid: int, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    t = db.get(Task, tid)
    if t and t.status == "queued":
        t.status = "cancelled"
        t.finished_at = utcnow()
        db.commit()
    return {"ok": True}


class RunIn(BaseModel):
    type: str
    user_id: int | None = None


@router.post("/tasks/run")
def run_task_now(body: RunIn, admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    if body.type not in ("hunt", "email_sync", "maintenance", "rematch", "prepare_resumes", "calendar_push"):
        raise HTTPException(400, "Unsupported task type")
    t = enqueue(db, body.type, {"force": True} if body.type == "hunt" else {}, user_id=body.user_id, priority=1, dedupe_key=f"admin:{body.type}:{body.user_id}")
    db.commit()
    return {"task_id": t.id if t else None}


@router.post("/tick")
def admin_tick(admin: User = Depends(get_admin_user)):
    from ..services.scheduler.worker import tick

    return tick()


@router.get("/logs")
def logs(category: str = "", level: str = "", user_id: int | None = None, q: str = "", page: int = 1, page_size: int = Query(100, le=500),
         admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    qy = select(ActivityLog)
    if category:
        qy = qy.where(ActivityLog.category.in_(category.split(",")))
    if level:
        qy = qy.where(ActivityLog.level.in_(level.split(",")))
    if user_id:
        qy = qy.where(ActivityLog.user_id == user_id)
    if q:
        qy = qy.where(ActivityLog.message.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(qy.subquery())) or 0
    rows = db.scalars(qy.order_by(ActivityLog.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    emails = dict(db.execute(select(User.id, User.email)).all())
    return {"total": total, "items": [{"id": a.id, "user": emails.get(a.user_id), "category": a.category, "action": a.action, "message": a.message, "level": a.level,
                                       "data": a.data, "at": iso(a.created_at)} for a in rows]}


@router.get("/health")
def health(admin: User = Depends(get_admin_user), db: Session = Depends(get_db)):
    return {"report": health_report(db), "advisor": advisor(db)}
