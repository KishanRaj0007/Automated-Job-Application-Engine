"""Serializers shared by the routers. Every query in the API filters by the
current user's id – that is the data-isolation boundary."""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import ApplicationAttempt, CalendarEvent, Document, EmailMessage, Job, ProfileItem, ResumeVersion, Skill, UserJob


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def own(db: Session, model, oid: int, user_id: int):
    """Fetch a row owned by the user or 404 (never 403, to avoid leaking existence)."""
    row = db.get(model, oid)
    if row is None or getattr(row, "user_id", None) != user_id:
        raise HTTPException(404, "Not found")
    return row


def job_out(j: Job, full: bool = False) -> dict:
    now = utcnow()
    ref = j.posted_at or j.first_seen_at
    d = {
        "id": j.id, "title": j.title, "company": j.company_name, "company_id": j.company_id, "location": j.location, "country": j.country,
        "workplace": j.workplace, "job_type": j.job_type, "experience_min": j.experience_min, "experience_max": j.experience_max,
        "salary_text": j.salary_text, "salary_min": j.salary_min, "salary_max": j.salary_max, "salary_currency": j.salary_currency, "salary_period": j.salary_period,
        "apply_url": j.apply_url, "ats": j.ats, "posted_at": iso(j.posted_at), "first_seen_at": iso(j.first_seen_at), "last_seen_at": iso(j.last_seen_at),
        "updated_at": iso(j.source_updated_at), "deadline": iso(j.deadline), "is_active": j.is_active, "closed_at": iso(j.closed_at), "link_status": j.link_status,
        "age_hours": round((now - ref).total_seconds() / 3600, 1) if ref else None, "is_repost": bool(j.repost_of_id),
        "posted_date_known": j.posted_at is not None,
    }
    if full:
        d["description"] = j.description
        d["requirements"] = j.requirements
        d["analysis_method"] = j.analysis_method
    return d


def freshness_label(uj: UserJob) -> str:
    j = uj.job
    ref = j.posted_at or j.first_seen_at
    if j.repost_of_id:
        return "reposted"
    if ref is None:
        return "unknown"
    h = (utcnow() - ref).total_seconds() / 3600
    if h <= 24:
        return "new"
    if h <= 72:
        return "recent"
    return "older"


def userjob_out(uj: UserJob, full: bool = False) -> dict:
    d = {
        "id": uj.id, "job": job_out(uj.job, full=full), "score": uj.score, "rank": uj.rank_score, "eligibility": uj.eligibility,
        "recommendation": uj.recommendation, "status": uj.status, "starred": uj.starred, "hidden": uj.hidden, "seen": uj.seen,
        "applied_at": iso(uj.applied_at), "applied_via": uj.applied_via, "resume_version_id": uj.resume_version_id, "queued_for_apply": uj.queued_for_apply,
        "job_profile_id": uj.job_profile_id, "freshness": freshness_label(uj), "matched_at": iso(uj.matched_at), "updated_at": iso(uj.updated_at),
        "days_since_applied": (utcnow() - uj.applied_at).days if uj.applied_at else None, "last_email_at": iso(uj.last_email_at),
    }
    m = uj.match or {}
    d["match"] = m if full else {k: m.get(k) for k in ("matched_skills", "missing_skills", "partial_skills", "strengths", "concerns", "rejection_reasons", "preference_issues", "relevant_items") if k in m}
    if full:
        d["notes"] = uj.notes
    return d


def item_out(i: ProfileItem) -> dict:
    return {
        "id": i.id, "kind": i.kind, "title": i.title, "organization": i.organization, "location": i.location, "start_date": i.start_date,
        "end_date": i.end_date, "dates_text": i.dates_text, "url": i.url, "tech": i.tech or [], "details": i.details or {},
        "bullets": [{"id": b.get("id"), "text": b.get("text", ""), "hidden": b.get("hidden", False), "from_template": bool(b.get("latex"))} for b in i.bullets or []],
        "include": i.include, "section": i.section, "verified": i.verified, "sort_order": i.sort_order, "source_doc_id": i.source_doc_id,
        "from_template": bool(i.template_ref), "updated_at": iso(i.updated_at),
    }


def skill_out(s: Skill) -> dict:
    return {"id": s.id, "name": s.name, "canonical": s.canonical, "category": s.category, "group": s.group, "proficiency": s.proficiency,
            "include": s.include, "source": s.source, "sort_order": s.sort_order}


def doc_out(d: Document) -> dict:
    return {"id": d.id, "kind": d.kind, "title": d.title, "filename": d.filename, "mime": d.mime, "size": d.size, "parse_status": d.parse_status,
            "parse_result": d.parse_result or {}, "parse_error": d.parse_error, "created_at": iso(d.created_at), "has_file": bool(d.file_id)}


def resume_out(r: ResumeVersion, full: bool = False) -> dict:
    d = {"id": r.id, "label": r.label, "kind": r.kind, "job_id": r.job_id, "user_job_id": r.user_job_id, "template_id": r.template_id, "parent_id": r.parent_id,
         "pages": r.pages, "method": r.method, "status": r.status, "error": r.error[:2000] if r.error else "", "created_at": iso(r.created_at),
         "has_pdf": bool(r.pdf_file_id), "keywords": r.keywords or [], "rewrites_count": len([x for x in r.rewrites or [] if x.get("after")])}
    if full:
        d.update({"tex_source": r.tex_source, "selection": r.selection, "rewrites": r.rewrites})
    return d


def attempt_out(a: ApplicationAttempt, uj: UserJob | None = None) -> dict:
    needs = dict(a.needs or {})
    return {
        "id": a.id, "user_job_id": a.user_job_id, "mode": a.mode, "adapter": a.adapter, "status": a.status, "needs": needs, "answers": a.answers or [],
        "log": a.log or [], "error": a.error, "confirmation_text": a.confirmation_text, "screenshot": bool(a.screenshot_file_id),
        "resume_version_id": a.resume_version_id, "created_at": iso(a.created_at), "started_at": iso(a.started_at), "finished_at": iso(a.finished_at),
        "job": job_out(uj.job) if uj else None,
    }


def email_out(e: EmailMessage, full: bool = False) -> dict:
    d = {"id": e.id, "sender": e.sender, "subject": e.subject, "snippet": e.snippet, "received_at": iso(e.received_at), "category": e.category,
         "confidence": e.confidence, "user_job_id": e.user_job_id, "extracted": e.extracted or {}, "method": e.method}
    if full:
        d["body"] = e.body
    return d


def event_out(e: CalendarEvent) -> dict:
    return {"id": e.id, "kind": e.kind, "title": e.title, "description": e.description, "location": e.location, "start_at": iso(e.start_at), "end_at": iso(e.end_at),
            "all_day": e.all_day, "user_job_id": e.user_job_id, "email_id": e.email_id, "google_link": e.google_link, "sync_status": e.sync_status, "sync_error": e.sync_error}
