"""Discovery feed, job details, preferences (job profiles), companies, skill gaps."""
from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..deps import get_current_user
from ..models import (
    ApplicationAttempt, Company, CompanyList, EmailMessage, Job, JobProfile, JobSource, Note, ResumeVersion, StatusEvent, User, UserJob,
)
from ..services.activity import log_activity
from ..services.discovery.normalize import norm_company
from ..services.matching.domains import DOMAINS
from ..services.profile.defaults import default_job_profile
from ..services.scheduler.queue import enqueue
from .common import attempt_out, email_out, iso, own, resume_out, userjob_out

router = APIRouter(prefix="/api", tags=["jobs"])


# ---------------------------------------------------------------------------
# Feed
# ---------------------------------------------------------------------------
@router.get("/jobs")
def feed(
    view: str = "feed", q: str = "", status: str = "", eligibility: str = "", recommendation: str = "", job_type: str = "", workplace: str = "",
    min_score: float = 0, fresh_hours: int = 0, starred: bool = False, include_hidden: bool = False, sort: str = "rank", source: str = "",
    company: str = "", deadline_soon: bool = False, profile_id: int | None = None, page: int = 1, page_size: int = Query(30, le=100),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    qy = select(UserJob).join(Job, Job.id == UserJob.job_id).where(UserJob.user_id == user.id)
    if view == "feed":
        qy = qy.where(UserJob.status.in_(["discovered", "shortlisted", "ready"]), Job.is_active.is_(True))
    if status:
        qy = qy.where(UserJob.status.in_(status.split(",")))
    if not include_hidden:
        qy = qy.where(UserJob.hidden.is_(False))
    if eligibility:
        qy = qy.where(UserJob.eligibility.in_(eligibility.split(",")))
    if recommendation:
        qy = qy.where(UserJob.recommendation.in_(recommendation.split(",")))
    if job_type:
        qy = qy.where(Job.job_type.in_(job_type.split(",")))
    if workplace:
        qy = qy.where(Job.workplace.in_(workplace.split(",")))
    if min_score:
        qy = qy.where(UserJob.score >= min_score)
    if starred:
        qy = qy.where(UserJob.starred.is_(True))
    if profile_id:
        qy = qy.where(UserJob.job_profile_id == profile_id)
    if fresh_hours:
        cut = utcnow() - timedelta(hours=fresh_hours)
        qy = qy.where(or_(Job.posted_at >= cut, and_(Job.posted_at.is_(None), Job.first_seen_at >= cut)))
    if deadline_soon:
        qy = qy.where(Job.deadline.is_not(None), Job.deadline >= utcnow(), Job.deadline <= utcnow() + timedelta(days=7))
    if company:
        qy = qy.where(Job.company_name.ilike(f"%{company}%"))
    if source:
        qy = qy.where(Job.id.in_(select(JobSource.job_id).where(JobSource.source == source)))
    if q:
        like = f"%{q.strip()}%"
        qy = qy.where(or_(Job.title.ilike(like), Job.company_name.ilike(like), Job.location.ilike(like)))
    total = db.scalar(select(func.count()).select_from(qy.subquery())) or 0
    order = {
        "rank": [UserJob.rank_score.desc()], "score": [UserJob.score.desc()], "newest": [func.coalesce(Job.posted_at, Job.first_seen_at).desc()],
        "deadline": [Job.deadline.is_(None), Job.deadline.asc()], "company": [Job.company_name.asc()], "updated": [UserJob.updated_at.desc()],
    }.get(sort, [UserJob.rank_score.desc()])
    rows = db.scalars(qy.order_by(*order, UserJob.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    srcs = {}
    if rows:
        for js in db.scalars(select(JobSource).where(JobSource.job_id.in_([r.job_id for r in rows]))).all():
            srcs.setdefault(js.job_id, []).append(js.source)
    out = []
    for r in rows:
        d = userjob_out(r)
        d["sources"] = sorted(set(srcs.get(r.job_id, [])))
        out.append(d)
    return {"total": total, "page": page, "page_size": page_size, "items": out}


@router.get("/jobs/stats")
def feed_stats(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    base = select(UserJob).join(Job, Job.id == UserJob.job_id).where(UserJob.user_id == user.id, UserJob.hidden.is_(False))
    cut = utcnow() - timedelta(hours=24)
    def c(q):
        return db.scalar(select(func.count()).select_from(q.subquery())) or 0
    active = base.where(UserJob.status.in_(["discovered", "shortlisted", "ready"]), Job.is_active.is_(True))
    return {
        "feed": c(active), "new_24h": c(active.where(or_(Job.posted_at >= cut, and_(Job.posted_at.is_(None), Job.first_seen_at >= cut)))),
        "recommended": c(active.where(UserJob.recommendation == "apply")), "eligible": c(active.where(UserJob.eligibility == "eligible")),
        "deadline_soon": c(active.where(Job.deadline.is_not(None), Job.deadline >= utcnow(), Job.deadline <= utcnow() + timedelta(days=7))),
        "starred": c(base.where(UserJob.starred.is_(True))), "unseen": c(active.where(UserJob.seen.is_(False))),
    }


@router.get("/jobs/{ujid}")
def job_detail(ujid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uj = own(db, UserJob, ujid, user.id)
    if not uj.seen:
        uj.seen = True
        db.commit()
    d = userjob_out(uj, full=True)
    d["sources"] = [{"source": s.source, "url": s.url, "first_seen_at": iso(s.first_seen_at), "last_seen_at": iso(s.last_seen_at)}
                    for s in db.scalars(select(JobSource).where(JobSource.job_id == uj.job_id)).all()]
    d["events"] = [{"from": e.from_status, "to": e.to_status, "reason": e.reason, "source": e.source, "at": iso(e.created_at)}
                   for e in db.scalars(select(StatusEvent).where(StatusEvent.user_job_id == uj.id).order_by(StatusEvent.id)).all()]
    d["notes_list"] = [{"id": n.id, "kind": n.kind, "content": n.content, "created_at": iso(n.created_at), "updated_at": iso(n.updated_at)}
                       for n in db.scalars(select(Note).where(Note.user_job_id == uj.id, Note.user_id == user.id).order_by(Note.id.desc())).all()]
    d["resumes"] = [resume_out(r) for r in db.scalars(select(ResumeVersion).where(ResumeVersion.user_id == user.id, ResumeVersion.user_job_id == uj.id).order_by(ResumeVersion.id.desc())).all()]
    d["attempts"] = [attempt_out(a) for a in db.scalars(select(ApplicationAttempt).where(ApplicationAttempt.user_job_id == uj.id, ApplicationAttempt.user_id == user.id).order_by(ApplicationAttempt.id.desc())).all()]
    d["emails"] = [email_out(e) for e in db.scalars(select(EmailMessage).where(EmailMessage.user_job_id == uj.id, EmailMessage.user_id == user.id).order_by(EmailMessage.received_at.desc())).all()]
    from ..services.apply.engine import classify_target, resolve_apply_url

    adapter, reason = classify_target(resolve_apply_url(uj.job))
    d["apply_support"] = {"adapter": adapter or "assisted", "auto": bool(adapter), "reason": reason}
    cl = db.scalar(select(CompanyList).where(CompanyList.user_id == user.id, CompanyList.company_id == uj.job.company_id)) if uj.job.company_id else None
    d["company_list"] = cl.list_type if cl else "neutral"
    return d


class UJPatch(BaseModel):
    status: str | None = None
    starred: bool | None = None
    hidden: bool | None = None
    notes: str | None = None
    reason: str = ""


VALID_STATUS = ["discovered", "shortlisted", "ready", "applied", "awaiting", "assessment", "interview", "offered", "rejected", "archived"]


def set_status(db: Session, uj: UserJob, new: str, reason: str, source: str = "user") -> None:
    if new not in VALID_STATUS:
        raise HTTPException(400, "Invalid status")
    if new == uj.status:
        return
    prev = uj.status
    if new == "archived":
        uj.status_before_archive = prev
    uj.status = new
    if new == "applied" and not uj.applied_at:
        uj.applied_at = utcnow()
        uj.applied_via = uj.applied_via or "manual"
    db.add(StatusEvent(user_id=uj.user_id, user_job_id=uj.id, from_status=prev, to_status=new, reason=reason[:300], source=source))


@router.patch("/jobs/{ujid}")
def patch_job(ujid: int, body: UJPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uj = own(db, UserJob, ujid, user.id)
    if body.status:
        set_status(db, uj, body.status, body.reason or "Manual update")
        log_activity("tracker", "status", f"{uj.job.company_name} – {uj.job.title}: → {body.status}", user_id=user.id)
    if body.starred is not None:
        uj.starred = body.starred
    if body.hidden is not None:
        uj.hidden = body.hidden
    if body.notes is not None:
        uj.notes = body.notes[:20000]
    db.commit()
    return userjob_out(uj)


class BulkIn(BaseModel):
    ids: list[int]
    action: str  # shortlist|hide|archive|status
    status: str = ""


@router.post("/jobs/bulk")
def bulk(body: BulkIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = 0
    for i in body.ids[:200]:
        uj = db.get(UserJob, i)
        if not uj or uj.user_id != user.id:
            continue
        if body.action == "hide":
            uj.hidden = True
        elif body.action == "unhide":
            uj.hidden = False
        elif body.action == "shortlist":
            set_status(db, uj, "shortlisted", "Bulk shortlist")
        elif body.action == "archive":
            set_status(db, uj, "archived", "Bulk archive")
        elif body.action == "status" and body.status:
            set_status(db, uj, body.status, "Bulk update")
        elif body.action == "star":
            uj.starred = True
        n += 1
    db.commit()
    return {"updated": n}


class NoteIn(BaseModel):
    content: str = Field(min_length=1, max_length=20000)
    kind: str = "note"


@router.post("/jobs/{ujid}/notes")
def add_note(ujid: int, body: NoteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uj = own(db, UserJob, ujid, user.id)
    n = Note(user_id=user.id, user_job_id=uj.id, kind=body.kind if body.kind in ("note", "interview", "prep") else "note", content=body.content)
    db.add(n)
    db.commit()
    return {"id": n.id, "kind": n.kind, "content": n.content, "created_at": iso(n.created_at)}


@router.put("/notes/{nid}")
def edit_note(nid: int, body: NoteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = own(db, Note, nid, user.id)
    n.content, n.kind = body.content, body.kind
    db.commit()
    return {"ok": True}


@router.delete("/notes/{nid}")
def del_note(nid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(own(db, Note, nid, user.id))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Manual add by URL / pasted description
# ---------------------------------------------------------------------------
def fetch_posting(url: str):
    """One posting from a URL: ATS public APIs first, then schema.org JSON-LD on the page."""
    from ..services.discovery.ats import BOARD_FETCHERS, DETAIL_FETCHERS, detect_ats_from_text
    from ..services.discovery.base import RawJob
    from ..services.discovery.careers import careers_detail

    det = detect_ats_from_text(url)
    if det and det[0] in BOARD_FETCHERS and det[0] != "workday":
        ats, token, extra = det
        for r in BOARD_FETCHERS[ats](token, **(extra or {})):
            rid = r.source_job_id.split(":")[-1]
            if rid and rid in url:
                if r.needs_detail and ats in DETAIL_FETCHERS:
                    r = DETAIL_FETCHERS[ats](r)
                return r
    raw = RawJob(source="manual", source_job_id="url:" + url[-200:], title="", company="", url=url, apply_url=url, needs_detail=True)
    return careers_detail(raw)


class AddJobIn(BaseModel):
    url: str = ""
    title: str = ""
    company: str = ""
    location: str = ""
    description: str = ""


@router.post("/jobs/add")
def add_job(body: AddJobIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.discovery.base import RawJob
    from ..services.discovery.runner import analyse, get_or_create_company, match_user, upsert

    raw = None
    if body.url:
        try:
            raw = fetch_posting(body.url)
        except Exception as e:  # noqa: BLE001
            if not body.description:
                raise HTTPException(400, f"Could not read that page ({e}). Paste the title and description instead.")
    if raw is None or not raw.title:
        if not (body.title and body.description):
            raise HTTPException(400, "Provide title and description (the page could not be read automatically).")
        raw = RawJob(source="manual", source_job_id=f"u{user.id}:{abs(hash(body.url or body.title + body.company))}", title=body.title, company=body.company,
                     location=body.location, description=body.description, apply_url=body.url, url=body.url, posted_at=None)
    else:
        raw.title = body.title or raw.title
        raw.company = body.company or raw.company
        raw.description = raw.description or body.description
    comp = get_or_create_company(db, raw.company) if raw.company else None
    job, is_new, _ = upsert(db, raw, comp)
    analyse(job, use_ai=True)
    db.commit()
    match_user(db, user.id, job_ids=[job.id])
    uj = db.scalar(select(UserJob).where(UserJob.user_id == user.id, UserJob.job_id == job.id))
    if uj is None:
        # user explicitly added it: keep it even if it does not match a profile
        from ..services.matching.context import build_context
        from ..services.matching.scorer import score_job

        prof = db.scalars(select(JobProfile).where(JobProfile.user_id == user.id, JobProfile.active.is_(True))).first()
        r = score_job(build_context(db, user.id), job, (prof.config if prof else {}) or {})
        uj = UserJob(user_id=user.id, job_id=job.id, status="shortlisted", score=r.score, rank_score=r.rank, eligibility=r.eligibility, recommendation=r.recommendation, match=r.as_dict())
        db.add(uj)
    elif uj.status == "discovered":
        set_status(db, uj, "shortlisted", "Added manually")
    db.commit()
    log_activity("discovery", "manual_add", f"Added manually: {job.company_name} – {job.title}", user_id=user.id)
    return userjob_out(uj)


# ---------------------------------------------------------------------------
# Hunt controls
# ---------------------------------------------------------------------------
@router.post("/hunt")
def hunt_now(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.scalar(select(JobProfile.id).where(JobProfile.user_id == user.id, JobProfile.active.is_(True))):
        raise HTTPException(400, "Create and activate a job profile first (Preferences).")
    t = enqueue(db, "hunt", {"force": False}, user_id=user.id, priority=1, dedupe_key=f"hunt:{user.id}", max_attempts=1)
    db.commit()
    return {"task_id": t.id if t else None, "status": t.status if t else "queued"}


@router.post("/rematch")
def rematch(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    enqueue(db, "rematch", {}, user_id=user.id, priority=2, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Preferences: job profiles
# ---------------------------------------------------------------------------
class JobProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    active: bool = True
    config: dict = {}


def jp_out(p: JobProfile) -> dict:
    return {"id": p.id, "name": p.name, "active": p.active, "config": {**default_job_profile(), **(p.config or {})}, "updated_at": iso(p.updated_at)}


@router.get("/job-profiles")
def list_profiles(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.matching.domains import search_queries

    rows = db.scalars(select(JobProfile).where(JobProfile.user_id == user.id).order_by(JobProfile.id)).all()
    return {"profiles": [jp_out(p) | {"queries": search_queries(p.config or {})} for p in rows], "domains": list(DOMAINS.keys()), "defaults": default_job_profile()}


@router.post("/job-profiles")
def create_profile(body: JobProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if (db.scalar(select(func.count()).select_from(JobProfile).where(JobProfile.user_id == user.id)) or 0) >= 10:
        raise HTTPException(400, "Up to 10 job profiles")
    p = JobProfile(user_id=user.id, name=body.name, active=body.active, config={**default_job_profile(), **body.config})
    db.add(p)
    db.commit()
    return jp_out(p)


@router.put("/job-profiles/{pid}")
def update_profile(pid: int, body: JobProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = own(db, JobProfile, pid, user.id)
    p.name, p.active, p.config = body.name, body.active, {**default_job_profile(), **body.config}
    db.commit()
    enqueue(db, "rematch", {}, user_id=user.id, priority=3, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return jp_out(p)


@router.post("/job-profiles/{pid}/duplicate")
def dup_profile(pid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = own(db, JobProfile, pid, user.id)
    n = JobProfile(user_id=user.id, name=f"{p.name} (copy)"[:200], active=False, config=dict(p.config or {}))
    db.add(n)
    db.commit()
    return jp_out(n)


@router.delete("/job-profiles/{pid}")
def del_profile(pid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(own(db, JobProfile, pid, user.id))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Companies: watchlist, whitelist / blacklist, career-page monitoring
# ---------------------------------------------------------------------------
def company_out(c: Company, cl: CompanyList | None, open_jobs: int = 0) -> dict:
    return {"id": c.id, "name": c.name, "website": c.website, "careers_url": c.careers_url, "ats": c.ats, "ats_token": c.ats_token, "company_type": c.company_type,
            "monitored": c.monitored, "seeded": c.seeded, "last_checked_at": iso(c.last_checked_at), "last_ok_at": iso(c.last_ok_at), "last_error": c.last_error[:300],
            "consecutive_failures": c.consecutive_failures, "jobs_last_seen": c.jobs_last_seen, "list_type": cl.list_type if cl else "neutral",
            "watch": bool(cl and cl.watch), "notes": cl.notes if cl else "", "open_jobs": open_jobs}


@router.get("/companies")
def list_companies(q: str = "", mine: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    lists = {cl.company_id: cl for cl in db.scalars(select(CompanyList).where(CompanyList.user_id == user.id)).all()}
    qy = select(Company)
    if mine:
        qy = qy.where(or_(Company.id.in_(list(lists.keys()) or [0]), Company.monitored.is_(True)))
    if q:
        qy = qy.where(Company.name.ilike(f"%{q}%"))
    rows = db.scalars(qy.order_by(Company.name).limit(300)).all()
    counts = dict(db.execute(select(Job.company_id, func.count()).where(Job.is_active.is_(True), Job.company_id.in_([c.id for c in rows] or [0])).group_by(Job.company_id)).all())
    return [company_out(c, lists.get(c.id), counts.get(c.id, 0)) for c in rows]


class CompanyIn(BaseModel):
    name: str = ""
    careers_url: str = ""
    list_type: str = "neutral"
    watch: bool = True
    company_type: str = ""
    notes: str = ""


@router.post("/companies")
def add_company(body: CompanyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.discovery.ats import detect_ats
    from ..services.discovery.runner import get_or_create_company

    ats, token = "", ""
    if body.careers_url:
        det = detect_ats(body.careers_url)
        if det:
            ats, token = det[0], det[1]
        else:
            ats = "jsonld"
    name = body.name or (token.replace("-", " ").title() if token else "")
    if not name:
        raise HTTPException(400, "Company name or a careers URL is required")
    c = get_or_create_company(db, name, ats, token)
    if body.careers_url and not c.careers_url:
        c.careers_url = body.careers_url
    if ats and not c.ats:
        c.ats, c.ats_token = ats, token
    if body.company_type:
        c.company_type = body.company_type
    cl = db.scalar(select(CompanyList).where(CompanyList.user_id == user.id, CompanyList.company_id == c.id))
    if cl is None:
        cl = CompanyList(user_id=user.id, company_id=c.id)
        db.add(cl)
    cl.list_type, cl.watch, cl.notes = body.list_type, body.watch, body.notes
    db.commit()
    log_activity("discovery", "company_added", f"Company {c.name} ({c.ats or 'no ATS detected'}) → {body.list_type}{', watching' if body.watch else ''}", user_id=user.id)
    return company_out(c, cl)


class CompanyListIn(BaseModel):
    list_type: str = "neutral"
    watch: bool = False
    notes: str = ""
    company_type: str | None = None


@router.put("/companies/{cid}/list")
def set_list(cid: int, body: CompanyListIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Company, cid)
    if not c:
        raise HTTPException(404, "Not found")
    cl = db.scalar(select(CompanyList).where(CompanyList.user_id == user.id, CompanyList.company_id == cid))
    if cl is None:
        cl = CompanyList(user_id=user.id, company_id=cid)
        db.add(cl)
    cl.list_type, cl.watch, cl.notes = body.list_type, body.watch, body.notes
    if body.company_type is not None and body.company_type in ("", "startup", "mnc", "product", "service"):
        c.company_type = body.company_type
    db.commit()
    enqueue(db, "rematch", {}, user_id=user.id, priority=4, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return company_out(c, cl)


@router.post("/companies/by-name")
def list_by_name(body: CompanyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Blacklist/whitelist straight from a job card (company may have no ATS)."""
    from ..services.discovery.runner import get_or_create_company

    c = get_or_create_company(db, body.name)
    if c is None:
        raise HTTPException(400, "Unknown company")
    return set_list(c.id, CompanyListIn(list_type=body.list_type, watch=body.watch, notes=body.notes), user, db)


# ---------------------------------------------------------------------------
# Skill-gap analysis
# ---------------------------------------------------------------------------
LEARN_HINTS = {
    "Docker": "Containerise one of your projects and push the image; add a docker-compose file.",
    "Kubernetes": "Deploy a small service on a free local cluster (kind/minikube); learn Deployments, Services, ConfigMaps.",
    "AWS": "AWS free tier: deploy a Spring Boot/Flask API on EC2 or Lambda; S3 + IAM basics; Cloud Practitioner is a cheap credential.",
    "Kafka": "Run Kafka in Docker; build a producer/consumer pair with Spring Kafka; learn partitions & consumer groups.",
    "Microservices": "Split a monolith project into 2-3 services with REST + a message queue; add an API gateway.",
    "System Design": "Study load balancing, caching, sharding, queues; practise designing URL shortener / rate limiter.",
    "Redis": "Add a Redis cache to an API project; learn TTLs, cache-aside, pub/sub.",
    "React": "Build a CRUD front-end for one of your back-end projects; learn hooks and state management.",
    "SQL": "Practise joins, window functions and indexing on LeetCode/HackerRank SQL tracks.",
    "Data Structures": "Daily DSA practice (arrays, trees, graphs, DP) on LeetCode – 2 problems/day.",
    "Spring Boot": "Build a REST API with Spring Boot + JPA + validation + tests; add Spring Security JWT auth.",
    "CI/CD": "Add a GitHub Actions workflow that tests and builds your project on every push.",
}


@router.get("/skill-gaps")
def skill_gaps(days: int = 30, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.skills.extract import skill_def

    rows = db.scalars(select(UserJob).where(UserJob.user_id == user.id, UserJob.matched_at >= utcnow() - timedelta(days=days), UserJob.eligibility != "ineligible")).all()
    miss, part, have = Counter(), Counter(), Counter()
    weight, gain = Counter(), Counter()
    for uj in rows:
        m = uj.match or {}
        w = 1.0 + (uj.score or 0) / 100
        n_sk = len(m.get("matched_skills") or []) + len(m.get("missing_skills") or []) + len(m.get("partial_skills") or [])
        for s in m.get("missing_skills") or []:
            miss[s] += 1
            weight[s] += w
            # skills carry 40 of 100 points, shared across the job's listed skills
            gain[s] += 40 / max(1, n_sk)
        for p in m.get("partial_skills") or []:
            part[p[0] if isinstance(p, list) else p] += 1
        for s in m.get("matched_skills") or []:
            have[s] += 1
    total = len(rows) or 1
    top = sorted(weight, key=lambda s: -weight[s])[:25]
    gaps = []
    for s in top:
        d = skill_def(s)
        gaps.append({"skill": s, "category": d.category, "jobs": miss[s], "share": round(miss[s] / total * 100, 1), "partial_jobs": part.get(s, 0),
                     "suggestion": LEARN_HINTS.get(s, f"Build a small project using {s} and add it to your career bank once done."),
                     # average match-score points gained on the jobs that ask for it
                     "impact": round(gain[s] / max(1, miss[s]), 1)})
    return {"jobs_analysed": len(rows), "gaps": gaps, "strengths": [{"skill": s, "jobs": n} for s, n in have.most_common(15)]}


@router.get("/domains")
def domains(user: User = Depends(get_current_user)):
    return {k: {"titles": v.get("titles", [])[:6], "skills": v.get("skills", [])[:10]} for k, v in DOMAINS.items()}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
