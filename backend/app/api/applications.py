"""Applying: one-click / queued automatic applications, action center
(questions, consent, review, live hand-over), assisted apply, limits and
automation settings."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..deps import get_current_user
from ..models import ApplicationAttempt, AutomationSettings, StoredFile, User, UserJob
from ..services.activity import log_activity
from ..services.apply.engine import classify_target, create_attempt, eligible_for_auto, mark_applied, queue_auto_applications, resolve_apply_url, resume_attempt_with_answers
from ..services.apply.limits import already_applied, limit_status
from ..services.scheduler.queue import enqueue
from ..services.storage import read_file
from .common import attempt_out, iso, own

router = APIRouter(prefix="/api", tags=["applications"])


class ApplyIn(BaseModel):
    user_job_id: int
    mode: str = "auto"  # auto|review|dry_run


@router.post("/apply")
def apply_now(body: ApplyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uj = own(db, UserJob, body.user_job_id, user.id)
    if body.mode not in ("auto", "review", "dry_run"):
        raise HTTPException(400, "Bad mode")
    dup = already_applied(db, user.id, uj.job)
    if dup and body.mode != "dry_run":
        raise HTTPException(409, f"Duplicate prevented: {dup}")
    pending = db.scalar(select(ApplicationAttempt).where(ApplicationAttempt.user_job_id == uj.id, ApplicationAttempt.status.in_(["queued", "running"])))
    if pending:
        return attempt_out(pending, uj)
    adapter, reason = classify_target(resolve_apply_url(uj.job))
    if body.mode == "auto":
        lim = limit_status(db, user.id)
        if lim.remaining_today <= 0:
            raise HTTPException(429, f"Daily/weekly application limit reached ({lim.today}/{lim.daily_limit} today, {lim.week}/{lim.weekly_limit} this week).")
    att = create_attempt(db, user.id, uj, body.mode)
    if uj.status in ("discovered", "shortlisted"):
        from .jobs import set_status

        set_status(db, uj, "ready", "Application started")
        db.commit()
    log_activity("apply", "requested", f"{body.mode} application requested: {uj.job.company_name} – {uj.job.title} ({adapter or 'assisted'})", user_id=user.id)
    return attempt_out(att, uj) | {"support": {"adapter": adapter or "assisted", "reason": reason}}


@router.get("/applications")
def attempts(status: str = "", limit: int = 100, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(ApplicationAttempt).where(ApplicationAttempt.user_id == user.id)
    if status:
        q = q.where(ApplicationAttempt.status.in_(status.split(",")))
    rows = db.scalars(q.order_by(ApplicationAttempt.id.desc()).limit(min(limit, 500))).all()
    ujs = {u.id: u for u in db.scalars(select(UserJob).where(UserJob.id.in_([r.user_job_id for r in rows] or [0]), UserJob.user_id == user.id)).all()}
    return [attempt_out(a, ujs.get(a.user_job_id)) for a in rows]


@router.get("/actions")
def action_center(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ApplicationAttempt).where(ApplicationAttempt.user_id == user.id, ApplicationAttempt.status.in_(["needs_action", "waiting_input", "unsupported"]))
                      .order_by(ApplicationAttempt.id.desc()).limit(100)).all()
    ujs = {u.id: u for u in db.scalars(select(UserJob).where(UserJob.id.in_([r.user_job_id for r in rows] or [0]), UserJob.user_id == user.id)).all()}
    out = []
    for a in rows:
        uj = ujs.get(a.user_job_id)
        if uj is None or (a.status == "unsupported" and uj.applied_at):
            continue
        out.append(attempt_out(a, uj))
    return out


@router.get("/applications/{aid}")
def attempt(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, ApplicationAttempt, aid, user.id)
    uj = db.get(UserJob, a.user_job_id)
    return attempt_out(a, uj)


@router.get("/applications/{aid}/screenshot")
def screenshot(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, ApplicationAttempt, aid, user.id)
    sf = db.get(StoredFile, a.screenshot_file_id) if a.screenshot_file_id else None
    if not sf or sf.user_id != user.id:
        raise HTTPException(404, "No screenshot")
    return Response(read_file(sf), media_type=sf.mime, headers={"Cache-Control": "private, max-age=60"})


@router.get("/applications/{aid}/live")
def live_frame(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, ApplicationAttempt, aid, user.id)
    fid = (a.needs or {}).get("live_file_id")
    sf = db.get(StoredFile, fid) if fid else None
    if not sf or sf.user_id != user.id:
        raise HTTPException(404, "No live view")
    return Response(read_file(sf), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


class LiveEvent(BaseModel):
    type: str  # click|type|key|scroll|done|cancel
    x: float | None = None
    y: float | None = None
    text: str = Field(default="", max_length=500)
    key: str = Field(default="", max_length=30)
    dy: float = 300


@router.post("/applications/{aid}/live")
def live_event(aid: int, ev: LiveEvent, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, ApplicationAttempt, aid, user.id)
    if (a.needs or {}).get("type") != "live" or a.status != "needs_action":
        raise HTTPException(400, "This application is not waiting for a live hand-over")
    if ev.type not in ("click", "type", "key", "scroll", "done", "cancel"):
        raise HTTPException(400, "Bad event")
    ui = dict(a.user_input or {})
    ui["events"] = list(ui.get("events") or []) + [ev.model_dump()]
    a.user_input = ui
    db.commit()
    return {"ok": True}


class AnswersIn(BaseModel):
    answers: dict[str, str] = {}
    consent: bool = False
    remember: bool = True


@router.post("/applications/{aid}/answers")
def answer(aid: int, body: AnswersIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, ApplicationAttempt, aid, user.id)
    if a.status not in ("waiting_input", "needs_action", "failed"):
        raise HTTPException(400, "This application is not waiting for answers")
    resume_attempt_with_answers(db, a, body.answers, body.consent, body.remember)
    return attempt_out(a, db.get(UserJob, a.user_job_id))


@router.post("/applications/{aid}/approve")
def approve(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Review mode: the user checked the filled form – submit it now."""
    a = own(db, ApplicationAttempt, aid, user.id)
    if a.status not in ("needs_action", "dry_run_ok"):
        raise HTTPException(400, "Nothing to approve")
    lim = limit_status(db, user.id)
    if lim.remaining_today <= 0:
        raise HTTPException(429, "Daily/weekly application limit reached")
    a.mode = "auto"
    a.status = "queued"
    a.finished_at = None
    db.flush()
    enqueue(db, "apply", {"attempt_id": a.id}, user_id=user.id, priority=1, dedupe_key=f"apply:{a.id}:approved")
    db.commit()
    return attempt_out(a, db.get(UserJob, a.user_job_id))


@router.post("/applications/{aid}/retry")
def retry(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, ApplicationAttempt, aid, user.id)
    if a.status in ("queued", "running", "submitted"):
        raise HTTPException(400, "Cannot retry this one")
    a.status, a.error, a.finished_at = "queued", "", None
    db.flush()
    enqueue(db, "apply", {"attempt_id": a.id}, user_id=user.id, priority=2, dedupe_key=f"apply:{a.id}:retry:{utcnow().timestamp():.0f}")
    db.commit()
    return attempt_out(a, db.get(UserJob, a.user_job_id))


@router.post("/applications/{aid}/cancel")
def cancel(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, ApplicationAttempt, aid, user.id)
    if a.status == "submitted":
        raise HTTPException(400, "Already submitted")
    if (a.needs or {}).get("type") == "live" and a.status == "needs_action":
        ui = dict(a.user_input or {})
        ui["events"] = list(ui.get("events") or []) + [{"type": "cancel"}]
        a.user_input = ui
    a.status = "cancelled"
    a.finished_at = utcnow()
    uj = db.get(UserJob, a.user_job_id)
    if uj:
        uj.queued_for_apply = False
    db.commit()
    return {"ok": True}


class ManualIn(BaseModel):
    user_job_id: int
    via: str = "assisted"  # assisted|manual
    resume_version_id: int | None = None
    attempt_id: int | None = None


@router.post("/applications/mark-applied")
def mark_manual(body: ManualIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Assisted apply finished by the user on the job site (LinkedIn, Naukri, Workday…)."""
    uj = own(db, UserJob, body.user_job_id, user.id)
    rv_id = body.resume_version_id or uj.resume_version_id
    if rv_id:
        from ..models import ResumeVersion

        own(db, ResumeVersion, rv_id, user.id)
    mark_applied(db, uj, body.via if body.via in ("assisted", "manual") else "manual", rv_id, "Marked as applied by you")
    if body.attempt_id:
        a = own(db, ApplicationAttempt, body.attempt_id, user.id)
        a.status = "submitted"
        a.mode = "assisted"
        a.finished_at = utcnow()
        a.confirmation_text = "Applied by you on the company/job site"
    db.commit()
    log_activity("apply", "manual", f"Marked applied: {uj.job.company_name} – {uj.job.title}", user_id=user.id)
    return {"ok": True}


@router.get("/limits")
def limits(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lim = limit_status(db, user.id).as_dict()
    a = db.get(AutomationSettings, user.id)
    queued = db.scalar(select(func.count()).select_from(ApplicationAttempt).where(ApplicationAttempt.user_id == user.id, ApplicationAttempt.status == "queued")) or 0
    lim.update({"queued": queued, "apply_enabled": bool(a and a.apply_enabled), "mode": a.apply_mode if a else "review"})
    return lim


@router.get("/auto-apply/preview")
def preview_auto(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Which jobs the current rules would apply to next (nothing is submitted)."""
    from .common import userjob_out

    rows = eligible_for_auto(db, user.id)
    lim = limit_status(db, user.id)
    return {"would_apply": [userjob_out(u) for u in rows[: max(lim.remaining_today, 0) or 10]], "eligible_total": len(rows), "remaining_today": lim.remaining_today}


@router.post("/auto-apply/run")
def run_auto(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = queue_auto_applications(db, user.id)
    return {"queued": n}


# ---------------------------------------------------------------------------
# Automation settings
# ---------------------------------------------------------------------------
class AutomationIn(BaseModel):
    discovery_enabled: bool | None = None
    resume_enabled: bool | None = None
    apply_enabled: bool | None = None
    email_enabled: bool | None = None
    calendar_enabled: bool | None = None
    schedule: dict | None = None
    apply_rules: dict | None = None
    daily_limit: int | None = Field(default=None, ge=0, le=200)
    weekly_limit: int | None = Field(default=None, ge=0, le=1000)
    apply_mode: str | None = None
    notify: dict | None = None


def auto_out(db: Session, a: AutomationSettings, user: User) -> dict:
    from ..services.scheduler.worker import next_hunt_at, schedule_of

    ov = a.admin_overrides or {}
    return {
        "discovery_enabled": a.discovery_enabled, "resume_enabled": a.resume_enabled, "apply_enabled": a.apply_enabled, "email_enabled": a.email_enabled,
        "calendar_enabled": a.calendar_enabled, "schedule": schedule_of(a), "apply_rules": a.apply_rules or {}, "daily_limit": a.daily_limit, "weekly_limit": a.weekly_limit,
        "apply_mode": a.apply_mode, "notify": a.notify or {}, "last_hunt_at": iso(a.last_hunt_at), "last_email_sync_at": iso(a.last_email_sync_at),
        "next_hunt_at": iso(next_hunt_at(a, user)), "admin_overrides": ov,
    }


@router.get("/automation")
def get_automation(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.get(AutomationSettings, user.id)
    if a is None:
        a = AutomationSettings(user_id=user.id)
        db.add(a)
        db.commit()
    from ..services.notify.service import DEFAULT_PREFS, prefs_for

    return auto_out(db, a, user) | {"notify_effective": prefs_for(db, user.id), "notify_types": list(DEFAULT_PREFS.keys())}


@router.put("/automation")
def put_automation(body: AutomationIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.get(AutomationSettings, user.id) or AutomationSettings(user_id=user.id)
    db.add(a)
    data = body.model_dump(exclude_none=True)
    if "apply_mode" in data and data["apply_mode"] not in ("auto", "review", "dry_run"):
        raise HTTPException(400, "apply_mode must be auto, review or dry_run")
    if "schedule" in data:
        s = data["schedule"]
        if s.get("mode") not in ("daily", "alternate", "weekdays", "interval", "off"):
            raise HTTPException(400, "Bad schedule mode")
        if s.get("mode") == "alternate" and not s.get("anchor"):
            s["anchor"] = utcnow().date().isoformat()
    if "apply_rules" in data:
        data["apply_rules"] = {**(a.apply_rules or {}), **data["apply_rules"]}
    ov = a.admin_overrides or {}
    if "daily_limit" in data and ov.get("max_daily") and data["daily_limit"] > int(ov["max_daily"]):
        raise HTTPException(400, f"The administrator capped your daily limit at {ov['max_daily']}")
    if "weekly_limit" in data and ov.get("max_weekly") and data["weekly_limit"] > int(ov["max_weekly"]):
        raise HTTPException(400, f"The administrator capped your weekly limit at {ov['max_weekly']}")
    for k, v in data.items():
        setattr(a, k, v)
    db.commit()
    log_activity("automation", "settings", "Automation settings updated: " + ", ".join(sorted(data.keys())), user_id=user.id)
    return auto_out(db, a, user)
