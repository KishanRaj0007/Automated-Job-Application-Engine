"""Application tracker board, analytics, dashboard summary, calendar, e-mails."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..deps import get_current_user
from ..models import (
    ActivityLog, ApplicationAttempt, AutomationSettings, CalendarEvent, EmailMessage, Job, JobSource, Notification, ResumeVersion, StatusEvent, User, UserJob,
)
from ..services.calendar.service import create_event, delete_from_google, ics_feed, push_to_google
from .common import email_out, event_out, iso, own, userjob_out

router = APIRouter(prefix="/api", tags=["tracker"])

BOARD = ["shortlisted", "ready", "applied", "awaiting", "assessment", "interview", "offered", "rejected", "archived"]


@router.get("/tracker")
def board(q: str = "", include_archived: bool = False, company: str = "", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    statuses = [s for s in BOARD if include_archived or s != "archived"]
    qy = select(UserJob).join(Job, Job.id == UserJob.job_id).where(UserJob.user_id == user.id, UserJob.status.in_(statuses))
    if q:
        like = f"%{q}%"
        qy = qy.where(or_(Job.title.ilike(like), Job.company_name.ilike(like), UserJob.notes.ilike(like)))
    if company:
        qy = qy.where(Job.company_name.ilike(f"%{company}%"))
    rows = db.scalars(qy.order_by(UserJob.updated_at.desc()).limit(1000)).all()
    rvs = {r.id: r for r in db.scalars(select(ResumeVersion).where(ResumeVersion.id.in_([u.resume_version_id for u in rows if u.resume_version_id] or [0]))).all()}
    cols: dict[str, list] = {s: [] for s in statuses}
    for u in rows:
        d = userjob_out(u)
        rv = rvs.get(u.resume_version_id)
        d["resume"] = {"id": rv.id, "label": rv.label} if rv else None
        cols[u.status].append(d)
    return {"columns": [{"status": s, "items": cols[s]} for s in statuses], "counts": {s: len(cols[s]) for s in statuses}}


@router.get("/history")
def history(page: int = 1, page_size: int = Query(50, le=200), q: str = "", status: str = "", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every application ever made (archived and rejected included) with the resume used."""
    qy = select(UserJob).join(Job, Job.id == UserJob.job_id).where(UserJob.user_id == user.id, UserJob.applied_at.is_not(None))
    if q:
        qy = qy.where(or_(Job.title.ilike(f"%{q}%"), Job.company_name.ilike(f"%{q}%")))
    if status:
        qy = qy.where(UserJob.status.in_(status.split(",")))
    total = db.scalar(select(func.count()).select_from(qy.subquery())) or 0
    rows = db.scalars(qy.order_by(UserJob.applied_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    rvs = {r.id: r for r in db.scalars(select(ResumeVersion).where(ResumeVersion.id.in_([u.resume_version_id for u in rows if u.resume_version_id] or [0]))).all()}
    items = []
    for u in rows:
        d = userjob_out(u)
        rv = rvs.get(u.resume_version_id)
        d["resume"] = {"id": rv.id, "label": rv.label, "created_at": iso(rv.created_at)} if rv else None
        d["emails"] = db.scalar(select(func.count()).select_from(EmailMessage).where(EmailMessage.user_job_id == u.id)) or 0
        items.append(d)
    return {"total": total, "items": items}


# ---------------------------------------------------------------------------
# Dashboard + analytics
# ---------------------------------------------------------------------------
@router.get("/dashboard")
def dashboard(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.apply.limits import limit_status
    from ..services.scheduler.worker import next_hunt_at

    now = utcnow()
    counts = dict(db.execute(select(UserJob.status, func.count()).where(UserJob.user_id == user.id).group_by(UserJob.status)).all())
    a = db.get(AutomationSettings, user.id)
    week = now - timedelta(days=7)
    applied_week = db.scalar(select(func.count()).select_from(UserJob).where(UserJob.user_id == user.id, UserJob.applied_at >= week)) or 0
    new_today = db.scalar(select(func.count()).select_from(UserJob).join(Job, Job.id == UserJob.job_id).where(
        UserJob.user_id == user.id, UserJob.created_at >= now - timedelta(hours=24), UserJob.hidden.is_(False))) or 0
    top = db.scalars(select(UserJob).join(Job, Job.id == UserJob.job_id).where(UserJob.user_id == user.id, UserJob.status.in_(["discovered", "shortlisted", "ready"]),
                                                                              UserJob.hidden.is_(False), Job.is_active.is_(True)).order_by(UserJob.rank_score.desc()).limit(6)).all()
    upcoming = db.scalars(select(CalendarEvent).where(CalendarEvent.user_id == user.id, CalendarEvent.start_at >= now - timedelta(hours=2), CalendarEvent.kind != "prep")
                          .order_by(CalendarEvent.start_at).limit(6)).all()
    actions = db.scalar(select(func.count()).select_from(ApplicationAttempt).where(ApplicationAttempt.user_id == user.id, ApplicationAttempt.status.in_(["needs_action", "waiting_input"]))) or 0
    unread = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0
    activity = db.scalars(select(ActivityLog).where(ActivityLog.user_id == user.id).order_by(ActivityLog.id.desc()).limit(12)).all()
    total_applied = db.scalar(select(func.count()).select_from(UserJob).where(UserJob.user_id == user.id, UserJob.applied_at.is_not(None))) or 0
    responded = db.scalar(select(func.count()).select_from(UserJob).where(UserJob.user_id == user.id, UserJob.applied_at.is_not(None),
                                                                          UserJob.status.in_(["assessment", "interview", "offered", "rejected"]))) or 0
    positive = db.scalar(select(func.count()).select_from(UserJob).where(UserJob.user_id == user.id, UserJob.status.in_(["assessment", "interview", "offered"]))) or 0
    deadlines = db.scalars(select(UserJob).join(Job, Job.id == UserJob.job_id).where(UserJob.user_id == user.id, UserJob.status.in_(["discovered", "shortlisted", "ready"]),
                                                                                    Job.deadline >= now, Job.deadline <= now + timedelta(days=5), UserJob.hidden.is_(False)).order_by(Job.deadline).limit(5)).all()
    return {
        "counts": counts, "applied_week": applied_week, "new_today": new_today, "total_applied": total_applied,
        "response_rate": round(responded / total_applied * 100, 1) if total_applied else None,
        "positive_rate": round(positive / total_applied * 100, 1) if total_applied else None,
        "limits": limit_status(db, user.id).as_dict(), "top_matches": [userjob_out(u) for u in top], "upcoming": [event_out(e) for e in upcoming],
        "deadlines": [userjob_out(u) for u in deadlines], "actions_pending": actions, "unread_notifications": unread,
        "activity": [{"id": x.id, "category": x.category, "action": x.action, "message": x.message, "level": x.level, "at": iso(x.created_at)} for x in activity],
        "automation": {"discovery": a.discovery_enabled, "apply": a.apply_enabled, "email": a.email_enabled, "resume": a.resume_enabled, "mode": a.apply_mode,
                       "last_hunt_at": iso(a.last_hunt_at), "next_hunt_at": iso(next_hunt_at(a, user)), "last_email_sync_at": iso(a.last_email_sync_at)} if a else None,
    }


@router.get("/analytics")
def analytics(months: int = 6, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = utcnow()
    since = now - timedelta(days=31 * months)
    applied = db.scalars(select(UserJob).where(UserJob.user_id == user.id, UserJob.applied_at >= since)).all()
    by_month: dict[str, Counter] = defaultdict(Counter)
    for u in applied:
        k = u.applied_at.strftime("%Y-%m")
        by_month[k]["applied"] += 1
        if u.status in ("assessment", "interview", "offered"):
            by_month[k]["progressed"] += 1
        if u.status == "interview":
            by_month[k]["interviews"] += 1
        if u.status == "offered":
            by_month[k]["offers"] += 1
        if u.status == "rejected":
            by_month[k]["rejected"] += 1
    months_list = []
    cur = datetime(now.year, now.month, 1)
    for _ in range(months):
        months_list.append(cur.strftime("%Y-%m"))
        cur = (cur - timedelta(days=1)).replace(day=1)
    monthly = [{"month": m, **{k: by_month[m].get(k, 0) for k in ("applied", "progressed", "interviews", "offers", "rejected")}} for m in reversed(months_list)]
    daily = Counter(u.applied_at.strftime("%Y-%m-%d") for u in applied if u.applied_at >= now - timedelta(days=30))
    days = [(now - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(29, -1, -1)]
    # funnel (all time)
    allu = db.scalars(select(UserJob).where(UserJob.user_id == user.id)).all()
    reached = Counter()
    order = ["discovered", "shortlisted", "ready", "applied", "awaiting", "assessment", "interview", "offered"]
    ev = db.execute(select(StatusEvent.user_job_id, StatusEvent.to_status).where(StatusEvent.user_id == user.id)).all()
    hit: dict[int, set] = defaultdict(set)
    for ujid, st in ev:
        hit[ujid].add(st)
    for u in allu:
        hit[u.id].add(u.status)
        if u.applied_at:
            hit[u.id].add("applied")
        best = max((order.index(s) for s in hit[u.id] if s in order), default=0)
        for s in order[: best + 1]:
            reached[s] += 1
    funnel = [{"stage": s, "count": reached.get(s, 0)} for s in ["discovered", "applied", "assessment", "interview", "offered"]]
    # company stats
    comp: dict[str, Counter] = defaultdict(Counter)
    for u in allu:
        if not u.applied_at:
            continue
        c = u.job.company_name or "Unknown"
        comp[c]["_total"] += 1
        comp[c][u.status] += 1
    companies = sorted(({"company": c, "applied": v["_total"], "awaiting": v.get("applied", 0) + v.get("awaiting", 0), "assessment": v.get("assessment", 0),
                         "interview": v.get("interview", 0), "offered": v.get("offered", 0), "rejected": v.get("rejected", 0), "archived": v.get("archived", 0)}
                        for c, v in comp.items()), key=lambda x: -x["applied"])[:40]
    # sources of applied jobs
    src = Counter()
    ids = [u.job_id for u in allu if u.applied_at]
    if ids:
        for js in db.scalars(select(JobSource).where(JobSource.job_id.in_(ids))).all():
            src[js.source] += 1
    via = Counter(u.applied_via or "unknown" for u in allu if u.applied_at)
    # response time
    resp_days = []
    for u in allu:
        if u.applied_at and u.status in ("assessment", "interview", "offered", "rejected"):
            first = db.scalar(select(func.min(StatusEvent.created_at)).where(StatusEvent.user_job_id == u.id, StatusEvent.to_status.in_(["assessment", "interview", "offered", "rejected"])))
            if first and first > u.applied_at:
                resp_days.append((first - u.applied_at).total_seconds() / 86400)
    score_buckets = Counter()
    for u in allu:
        if u.applied_at:
            b = int((u.score or 0) // 10 * 10)
            score_buckets[(b, u.status in ("assessment", "interview", "offered"))] += 1
    by_score = [{"bucket": f"{b}-{b + 9}", "applied": score_buckets[(b, False)] + score_buckets[(b, True)], "progressed": score_buckets[(b, True)]} for b in range(30, 100, 10)]
    return {
        "monthly": monthly, "daily": [{"day": d, "applied": daily.get(d, 0)} for d in days], "funnel": funnel, "companies": companies,
        "sources": [{"source": k, "count": v} for k, v in src.most_common(12)], "via": [{"via": k, "count": v} for k, v in via.items()],
        "avg_response_days": round(sum(resp_days) / len(resp_days), 1) if resp_days else None, "by_score": by_score,
        "status_counts": dict(Counter(u.status for u in allu)),
    }


# ---------------------------------------------------------------------------
# Calendar
# ---------------------------------------------------------------------------
@router.get("/calendar")
def events(start: str = "", end: str = "", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(CalendarEvent).where(CalendarEvent.user_id == user.id)
    try:
        if start:
            q = q.where(CalendarEvent.start_at >= datetime.fromisoformat(start.replace("Z", "")))
        if end:
            q = q.where(CalendarEvent.start_at <= datetime.fromisoformat(end.replace("Z", "")))
    except ValueError:
        raise HTTPException(400, "Bad date")
    rows = db.scalars(q.order_by(CalendarEvent.start_at).limit(500)).all()
    ujs = {u.id: u for u in db.scalars(select(UserJob).where(UserJob.user_id == user.id, UserJob.id.in_([e.user_job_id for e in rows if e.user_job_id] or [0]))).all()}
    out = []
    for e in rows:
        d = event_out(e)
        uj = ujs.get(e.user_job_id)
        d["job"] = {"title": uj.job.title, "company": uj.job.company_name} if uj else None
        out.append(d)
    return {"events": out, "ics_url": f"/ics/{user.ics_token}.ics" if user.ics_token else None}


class EventIn(BaseModel):
    kind: str = "interview"
    title: str = Field(min_length=1, max_length=400)
    start_at: datetime
    end_at: datetime | None = None
    description: str = ""
    location: str = ""
    user_job_id: int | None = None
    all_day: bool = False


@router.post("/calendar")
def add_event(body: EventIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.user_job_id:
        own(db, UserJob, body.user_job_id, user.id)
    st = body.start_at.replace(tzinfo=None) if body.start_at.tzinfo is None else body.start_at.astimezone(tz=None).replace(tzinfo=None)
    from zoneinfo import ZoneInfo

    if body.start_at.tzinfo is not None:
        st = body.start_at.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    en = None
    if body.end_at:
        en = body.end_at.astimezone(ZoneInfo("UTC")).replace(tzinfo=None) if body.end_at.tzinfo else body.end_at
    ev = create_event(db, user.id, body.kind if body.kind in ("interview", "assessment", "deadline", "followup", "other", "prep") else "other", body.title, st, body.description,
                      body.location, user_job_id=body.user_job_id, end=en, all_day=body.all_day)
    if body.user_job_id and body.kind in ("interview", "assessment"):
        uj = db.get(UserJob, body.user_job_id)
        from .jobs import set_status

        if uj.status in ("discovered", "shortlisted", "ready", "applied", "awaiting") or (uj.status == "assessment" and body.kind == "interview"):
            set_status(db, uj, body.kind, "Calendar event added")
            db.commit()
    return event_out(ev)


@router.delete("/calendar/{eid}")
def del_event(eid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    e = own(db, CalendarEvent, eid, user.id)
    delete_from_google(db, e)
    db.delete(e)
    db.commit()
    return {"ok": True}


@router.post("/calendar/{eid}/sync")
def sync_event(eid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    e = own(db, CalendarEvent, eid, user.id)
    ok = push_to_google(db, e)
    return event_out(e) | {"synced": ok}


@router.post("/calendar/ics-token")
def rotate_ics(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..security import new_token

    user.ics_token = new_token(24)
    db.commit()
    return {"ics_url": f"/ics/{user.ics_token}.ics"}


ics_router = APIRouter(tags=["ics"])


@ics_router.get("/ics/{token}.ics")
def ics(token: str, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.ics_token == token, User.is_active.is_(True)))
    if not u or len(token) < 20:
        raise HTTPException(404, "Not found")
    return Response(ics_feed(db, u.id), media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "private, max-age=900"})


# ---------------------------------------------------------------------------
# E-mails
# ---------------------------------------------------------------------------
@router.get("/emails")
def emails(category: str = "", unmatched: bool = False, page: int = 1, page_size: int = Query(50, le=200), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(EmailMessage).where(EmailMessage.user_id == user.id)
    if category:
        q = q.where(EmailMessage.category.in_(category.split(",")))
    if unmatched:
        q = q.where(EmailMessage.user_job_id.is_(None), EmailMessage.category != "job_alert")
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(EmailMessage.received_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    ujs = {u.id: u for u in db.scalars(select(UserJob).where(UserJob.user_id == user.id, UserJob.id.in_([e.user_job_id for e in rows if e.user_job_id] or [0]))).all()}
    out = []
    for e in rows:
        d = email_out(e)
        uj = ujs.get(e.user_job_id)
        d["job"] = {"title": uj.job.title, "company": uj.job.company_name, "status": uj.status} if uj else None
        out.append(d)
    cats = dict(db.execute(select(EmailMessage.category, func.count()).where(EmailMessage.user_id == user.id).group_by(EmailMessage.category)).all())
    return {"total": total, "items": out, "categories": cats}


@router.get("/emails/{eid}")
def email_detail(eid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return email_out(own(db, EmailMessage, eid, user.id), full=True)


class EmailPatch(BaseModel):
    user_job_id: int | None = None
    category: str | None = None
    apply_status: bool = True


@router.patch("/emails/{eid}")
def email_patch(eid: int, body: EmailPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Correct the classifier: re-link an e-mail to an application or change its category."""
    from ..services.email.sync import CATEGORY_STATUS, advance

    e = own(db, EmailMessage, eid, user.id)
    if body.category:
        e.category = body.category
        e.method = "user"
    if body.user_job_id is not None:
        if body.user_job_id == 0:
            e.user_job_id = None
        else:
            uj = own(db, UserJob, body.user_job_id, user.id)
            e.user_job_id = uj.id
            new = CATEGORY_STATUS.get(e.category)
            if body.apply_status and new:
                advance(db, uj, new, f"E-mail (linked by you): {e.subject[:150]}")
    db.commit()
    return email_out(e)
