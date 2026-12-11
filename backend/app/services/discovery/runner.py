"""Discovery pipeline: fetch -> normalise -> dedupe/upsert -> analyse -> match.

Jobs are shared between users (public data), matching is per user. A source
is skipped if it ran recently (per-source min interval) – the result is
still matched for every user, which keeps external requests low."""
from __future__ import annotations

import copy
import logging
import time
from collections import defaultdict
from datetime import timedelta

from rapidfuzz import fuzz
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...db import SessionLocal, utcnow
from ...models import (
    ApplicationAttempt,
    AutomationSettings,
    Company,
    CompanyList,
    Job,
    JobProfile,
    JobSource,
    SourceState,
    UserJob,
)
from ..activity import log_activity
from ..llm.client import is_available as llm_available
from ..settings_store import get_setting
from ..matching.context import apply_profile_overrides, build_context
from ..matching.domains import search_queries
from ..matching.requirements import ai_requirements, extract_requirements, merge_requirements
from ..matching.scorer import prefilter, score_job
from .ats import BOARD_FETCHERS, DETAIL_FETCHERS
from .base import RawJob, SourceError
from .careers import careers_detail, careers_page
from .feeds import DETAIL_FNS, SOURCES
from .normalize import (
    fingerprint,
    infer_country,
    infer_job_type,
    infer_workplace,
    norm_company,
    norm_title,
    parse_deadline,
    parse_experience,
    parse_salary,
)
from .seed_companies import SEED_COMPANIES

log = logging.getLogger("venator.discovery")

# In-process caches so several users hunting within the same window share one
# fetch per board/query (keeps external requests and rate limits low).
_BOARD_CACHE: dict[int, tuple[float, list[RawJob]]] = {}
_SEARCH_CACHE: dict[tuple, tuple[float, list[RawJob]]] = {}
BOARD_TTL = 50 * 60


# ---------------------------------------------------------------------------
# Source registry & state
# ---------------------------------------------------------------------------
def ensure_sources(db: Session) -> None:
    existing = {s.name for s in db.scalars(select(SourceState)).all()}
    for name, meta in SOURCES.items():
        if name not in existing:
            db.add(SourceState(name=name, enabled=meta["default"], config={}))
    for name in ("company_boards", "careers_pages", "email_alerts"):
        if name not in existing:
            db.add(SourceState(name=name, enabled=True, config={}))
    db.commit()


def seed_companies(db: Session) -> int:
    n = 0
    for name, ats, token, ctype in SEED_COMPANIES:
        exists = db.scalar(select(Company).where(Company.ats == ats, Company.ats_token == token))
        if exists:
            continue
        db.add(Company(name=name, norm_name=norm_company(name), ats=ats, ats_token=token, company_type=ctype, monitored=True, seeded=True))
        n += 1
    db.commit()
    return n


def get_or_create_company(db: Session, name: str, ats: str = "", token: str = "") -> Company | None:
    if not name:
        return None
    nn = norm_company(name)
    comp = None
    if ats and token:
        comp = db.scalar(select(Company).where(Company.ats == ats, Company.ats_token == token))
    if comp is None and nn:
        comp = db.scalar(select(Company).where(Company.norm_name == nn))
    if comp is None:
        comp = Company(name=name.strip()[:300], norm_name=nn, ats=ats, ats_token=token)
        db.add(comp)
        db.flush()
    elif ats and not comp.ats:
        comp.ats, comp.ats_token = ats, token
    return comp


# ---------------------------------------------------------------------------
# Upsert with cross-platform de-duplication
# ---------------------------------------------------------------------------
def _find_duplicate(db: Session, raw: RawJob, fp: str) -> Job | None:
    job = db.scalar(select(Job).where(Job.fingerprint == fp).order_by(Job.id))
    if job:
        return job
    # fuzzy: same company, similar title, recent
    nc = norm_company(raw.company)
    if not nc:
        return None
    since = utcnow() - timedelta(days=45)
    cands = db.scalars(select(Job).join(Company, Company.id == Job.company_id, isouter=True).where(Job.first_seen_at >= since, or_(Company.norm_name == nc, Job.company_name == raw.company)).limit(200)).all()
    nt = norm_title(raw.title)
    best, best_s = None, 0
    for c in cands:
        s = fuzz.token_set_ratio(nt, norm_title(c.title))
        if s > best_s:
            best, best_s = c, s
    if best and best_s >= 93:
        from .normalize import primary_city

        a, b = primary_city(raw.location), primary_city(best.location)
        if not a or not b or a == b or "remote" in (a, b):
            return best
    return None


def upsert(db: Session, raw: RawJob, company: Company | None) -> tuple[Job, bool, bool]:
    """Returns (job, is_new, changed)."""
    now = utcnow()
    src = db.scalar(select(JobSource).where(JobSource.source == raw.source, JobSource.source_job_id == raw.source_job_id))
    if src:
        job = db.get(Job, src.job_id)
        src.last_seen_at = now
        if job:
            job.last_seen_at = now
            changed = False
            if raw.description and len(raw.description) > len(job.description or "") + 50:
                job.description = raw.description
                changed = True
            if raw.updated_at and (not job.source_updated_at or raw.updated_at > job.source_updated_at):
                job.source_updated_at = raw.updated_at
                changed = True
            # The employer edited the title (or a parser fix produced a cleaner one). Only follow it when this
            # source is the job's sole source, so a listing merged across boards never flips between wordings.
            title = (raw.title or "").strip()[:300]
            if title and title != job.title and db.scalar(select(func.count()).select_from(JobSource).where(JobSource.job_id == job.id)) == 1:
                job.title = title
                if raw.company:
                    job.company_name = raw.company.strip()[:200]
                job.fingerprint = fingerprint(job.company_name, job.title, job.location)
                job.source_updated_at = now
                changed = True
            if not job.is_active:
                job.is_active, job.closed_at = True, None
            return job, False, changed
    fp = fingerprint(raw.company, raw.title, raw.location)
    dup = _find_duplicate(db, raw, fp)
    if dup:
        db.add(JobSource(job_id=dup.id, source=raw.source, source_job_id=raw.source_job_id, url=raw.url or raw.apply_url))
        db.flush()  # session uses autoflush=False: make the new source visible to later lookups in this batch
        dup.last_seen_at = now
        if raw.description and len(raw.description) > len(dup.description or "") + 50:
            dup.description = raw.description
        # prefer direct ATS apply links over aggregator links
        if raw.ats in BOARD_FETCHERS and dup.ats not in BOARD_FETCHERS:
            dup.apply_url, dup.ats, dup.ats_ref = raw.apply_url, raw.ats, raw.ats_ref
        if raw.posted_at and (not dup.posted_at or raw.posted_at < dup.posted_at):
            dup.posted_at = raw.posted_at
        return dup, False, True
    jt = infer_job_type(raw.title, raw.job_type, raw.description)
    exp_min, exp_max = parse_experience(raw.description, raw.title, raw.experience_text)
    smin, smax, scur, sper = raw.salary_min, raw.salary_max, raw.salary_currency, raw.salary_period
    if smin is None and smax is None:
        smin, smax, scur2, sper2 = parse_salary(raw.salary_text)
        scur, sper = scur or scur2, sper or sper2
    country = infer_country(raw.location, raw.country)
    # repost detection: same fingerprint seen before but closed, or same title+company older
    repost_of = None
    old = db.scalar(select(Job).where(Job.fingerprint == fp, Job.is_active.is_(False)).order_by(Job.id.desc()))
    if old:
        repost_of = old.id
    job = Job(
        fingerprint=fp, title=raw.title[:400], company_id=company.id if company else None, company_name=(company.name if company else raw.company)[:300],
        location=raw.location[:400], country=country, workplace=infer_workplace(raw.location, raw.title, raw.description, raw.workplace),
        job_type=jt, experience_min=exp_min, experience_max=exp_max, salary_min=smin, salary_max=smax, salary_currency=scur or "",
        salary_period=sper or "", salary_text=(raw.salary_text or "")[:200], description=raw.description or "", apply_url=raw.apply_url or raw.url,
        ats=raw.ats, ats_ref=raw.ats_ref or {}, posted_at=raw.posted_at, source_updated_at=raw.updated_at, first_seen_at=now, last_seen_at=now,
        deadline=raw.deadline or parse_deadline(raw.description), repost_of_id=repost_of,
    )
    db.add(job)
    db.flush()
    db.add(JobSource(job_id=job.id, source=raw.source, source_job_id=raw.source_job_id, url=raw.url or raw.apply_url))
    db.flush()
    return job, True, True


def analyse(job: Job, use_ai: bool = False) -> None:
    rules = extract_requirements(job.title, job.description, job.job_type)
    ai = ai_requirements(job.title, job.company_name, job.description) if use_ai and len(job.description or "") > 200 else None
    req = merge_requirements(rules, ai)
    job.requirements = req
    job.analysis_method = req.get("method", "rules")
    if req.get("experience_min") is not None:
        job.experience_min = req["experience_min"]
        job.experience_max = req.get("experience_max")
    if ai and ai.get("ai_job_type") in ("internship", "full_time", "part_time", "contract", "trainee"):
        job.job_type = ai["ai_job_type"]


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------
def _mark(db: Session, name: str, ok: bool, n: int = 0, err: str = "") -> None:
    st = db.get(SourceState, name) or SourceState(name=name)
    st.last_run_at = utcnow()
    if ok:
        st.last_ok_at = utcnow()
        st.consecutive_failures = 0
        st.last_error = ""
        st.jobs_last_run = n
        st.total_jobs = (st.total_jobs or 0) + n
    else:
        st.consecutive_failures = (st.consecutive_failures or 0) + 1
        st.last_error = err[:1000]
    db.merge(st)
    db.commit()


def fetch_company_boards(db: Session, company_ids: set[int] | None, queries: list[str], force: bool = False) -> list[tuple[RawJob, Company]]:
    out = []
    q = select(Company).where(Company.ats != "", Company.ats_token != "")
    comps = db.scalars(q).all()
    for comp in comps:
        if company_ids is not None and comp.id not in company_ids and not comp.monitored:
            continue
        if comp.consecutive_failures >= 6 and comp.last_checked_at and utcnow() - comp.last_checked_at < timedelta(days=1):
            continue  # unhealthy board: retry once a day
        cached = _BOARD_CACHE.get(comp.id)
        if not force and cached and time.monotonic() - cached[0] < BOARD_TTL and comp.ats != "workday":
            out.extend((r, comp) for r in cached[1])
            continue
        fetch = BOARD_FETCHERS.get(comp.ats)
        if comp.ats == "careers" or not fetch:
            continue
        comp.last_checked_at = utcnow()
        try:
            kw = dict(comp.ats_extra or {})
            if comp.ats == "workday":
                kw["search"] = queries
            raws = fetch(comp.ats_token, company=comp.name, **kw)
            comp.last_ok_at = utcnow()
            comp.consecutive_failures = 0
            comp.last_error = ""
            comp.jobs_last_seen = len(raws)
            _BOARD_CACHE[comp.id] = (time.monotonic(), raws)
            out.extend((r, comp) for r in raws)
        except Exception as e:
            comp.consecutive_failures += 1
            comp.last_error = str(e)[:500]
            log.warning("board %s/%s failed: %s", comp.ats, comp.ats_token, e)
        db.commit()
        time.sleep(0.3)
    return out


def fetch_career_pages(db: Session, company_ids: set[int] | None) -> list[tuple[RawJob, Company]]:
    out = []
    comps = db.scalars(select(Company).where(Company.ats == "careers", Company.careers_url != "")).all()
    for comp in comps:
        if company_ids is not None and comp.id not in company_ids:
            continue
        if comp.last_checked_at and utcnow() - comp.last_checked_at < timedelta(hours=3):
            continue
        comp.last_checked_at = utcnow()
        try:
            raws = careers_page(comp.careers_url, company=comp.name)
            comp.last_ok_at, comp.consecutive_failures, comp.last_error, comp.jobs_last_seen = utcnow(), 0, "", len(raws)
            out.extend((r, comp) for r in raws)
        except Exception as e:
            comp.consecutive_failures += 1
            comp.last_error = str(e)[:500]
        db.commit()
    return out


def fetch_search_sources(db: Session, queries: list[str], locations: list[str], only: list[str] | None = None, force: bool = False) -> list[RawJob]:
    out: list[RawJob] = []
    for name, meta in SOURCES.items():
        if only and name not in only:
            continue
        st = db.get(SourceState, name)
        if not st or not st.enabled:
            continue
        key = (name, tuple(sorted(queries)), tuple(sorted(locations)))
        cached = _SEARCH_CACHE.get(key)
        if not force and cached and time.monotonic() - cached[0] < meta.get("min_interval_h", 3) * 3600:
            out.extend(cached[1])
            continue
        if st.consecutive_failures >= 5 and st.last_run_at and utcnow() - st.last_run_at < timedelta(hours=12):
            continue
        if meta.get("needs_key") and not get_setting(meta["needs_key"]):
            continue
        try:
            raws = meta["fn"](queries, locations, st.config or {})
            _SEARCH_CACHE[key] = (time.monotonic(), raws)
            _mark(db, name, True, len(raws))
            out.extend(raws)
            log_activity("discovery", "source_ok", f"{meta['label']}: {len(raws)} postings", data={"source": name, "count": len(raws)})
        except Exception as e:
            _mark(db, name, False, err=str(e))
            log_activity("discovery", "source_failed", f"{meta['label']} failed: {e}", level="warning", data={"source": name})
    return out


def fetch_detail(raw: RawJob) -> RawJob:
    try:
        if raw.source == "careers":
            return careers_detail(raw)
        fn = DETAIL_FETCHERS.get(raw.ats) or DETAIL_FNS.get(raw.source)
        if fn:
            return fn(raw)
    except Exception as e:
        log.info("detail fetch failed for %s: %s", raw.url, e)
    return raw


# ---------------------------------------------------------------------------
# Main entry points
# ---------------------------------------------------------------------------
def run_discovery_for_user(user_id: int, force: bool = False, max_ai: int = 15) -> dict:
    """Full hunt for one user: discover, analyse, match. Returns stats."""
    db = SessionLocal()
    t0 = time.monotonic()
    stats = defaultdict(int)
    try:
        ensure_sources(db)
        profiles = db.scalars(select(JobProfile).where(JobProfile.user_id == user_id, JobProfile.active.is_(True))).all()
        if not profiles:
            log_activity("discovery", "skipped", "No active job profile – create one in Preferences", user_id=user_id, level="warning")
            return {"skipped": "no_active_profile"}
        queries: list[str] = []
        locations: list[str] = []
        for p in profiles:
            queries += search_queries(p.config or {})
            locations += (p.config or {}).get("cities") or []
            locations += (p.config or {}).get("countries") or []
        queries = list(dict.fromkeys(queries))[:8]
        locations = list(dict.fromkeys(locations))[:4] or ["India"]
        watched = {cl.company_id for cl in db.scalars(select(CompanyList).where(CompanyList.user_id == user_id, CompanyList.watch.is_(True))).all()}
        log_activity("discovery", "hunt_started", f"Hunting with queries: {', '.join(queries)}", user_id=user_id, data={"queries": queries, "locations": locations})

        candidates: list[tuple[RawJob, Company | None]] = []
        st_boards = db.get(SourceState, "company_boards")
        if st_boards is None or st_boards.enabled:
            board_jobs = fetch_company_boards(db, watched | {c.id for c in db.scalars(select(Company).where(Company.monitored.is_(True))).all()}, queries, force=force)
            candidates += board_jobs
            stats["board_postings"] = len(board_jobs)
        st_pages = db.get(SourceState, "careers_pages")
        if st_pages is None or st_pages.enabled:
            candidates += fetch_career_pages(db, watched)
        search_raws = fetch_search_sources(db, queries, locations, force=force)
        stats["search_postings"] = len(search_raws)
        for r in search_raws:
            candidates.append((r, None))

        # Cheap relevance pre-filter on raw postings *before* touching the DB
        base_ctx = build_context(db, user_id)
        ctxs = [(p, apply_profile_overrides(copy.deepcopy(base_ctx), p.config or {})) for p in profiles]

        class _Tmp:  # lightweight stand-in for prefiltering raw postings
            pass

        new_job_ids: list[int] = []
        touched: list[int] = []
        details_budget = 40
        seen_keys: set[tuple[str, str]] = set()
        for raw, comp in candidates:
            if not raw.title:
                continue
            key = (raw.source, str(raw.source_job_id))
            if key in seen_keys:  # same posting returned by several queries
                continue
            seen_keys.add(key)
            tmp = _Tmp()
            tmp.title, tmp.company_name, tmp.description = raw.title, raw.company, raw.description or ""
            tmp.job_type = infer_job_type(raw.title, raw.job_type, raw.description)
            tmp.location, tmp.country = raw.location or "", infer_country(raw.location, raw.country)
            tmp.workplace = infer_workplace(raw.location, raw.title, raw.description, raw.workplace)
            tmp.requirements = {"required_skills": []}
            if not any(prefilter(c, tmp, p.config or {}) for p, c in ctxs):
                continue  # irrelevant to every active profile of this user: never stored
            if raw.needs_detail and details_budget > 0:
                exists = db.scalar(select(JobSource.id).where(JobSource.source == raw.source, JobSource.source_job_id == raw.source_job_id))
                if not exists:
                    raw = fetch_detail(raw)
                    details_budget -= 1
            if comp is None:
                comp = get_or_create_company(db, raw.company)
            job, is_new, changed = upsert(db, raw, comp)
            if is_new:
                new_job_ids.append(job.id)
                stats["new_jobs"] += 1
            if is_new or changed or not job.requirements:
                touched.append(job.id)
        db.commit()

        # mark postings that disappeared from boards we fully fetched as closed
        stats["closed"] = close_missing(db, candidates)

        # analyse (rules for all, AI for the most promising)
        use_ai = llm_available()
        ai_left = max_ai if use_ai else 0
        for jid in dict.fromkeys(touched):
            job = db.get(Job, jid)
            if not job:
                continue
            pre = any(prefilter(c, job, p.config or {}) for p, c in ctxs)
            analyse(job, use_ai=bool(pre and ai_left > 0))
            if pre and job.analysis_method == "llm":
                ai_left -= 1
                stats["ai_analysed"] += 1
        db.commit()
        m = match_user(db, user_id, profiles, ctxs, job_ids=list(dict.fromkeys(touched)) or None)
        stats.update(m)
        aut = db.get(AutomationSettings, user_id)
        if aut:
            aut.last_hunt_at = utcnow()
            db.commit()
        stats["seconds"] = round(time.monotonic() - t0, 1)
        log_activity("discovery", "hunt_finished", f"Hunt done: {stats['new_jobs']} new postings, {m.get('matched', 0)} relevant, {m.get('apply_recommended', 0)} recommended", user_id=user_id, data=dict(stats))
        return dict(stats)
    finally:
        db.close()


def close_missing(db: Session, candidates: list[tuple[RawJob, Company | None]]) -> int:
    """For ATS boards fetched completely, postings no longer listed are closed."""
    by_board: dict[tuple[str, str], set[str]] = defaultdict(set)
    for raw, comp in candidates:
        if comp is not None and raw.source in ("greenhouse", "lever", "ashby", "recruitee", "workable", "smartrecruiters"):
            by_board[(raw.source, comp.ats_token)].add(raw.source_job_id)
    n = 0
    for (source, token), ids in by_board.items():
        if not ids:
            continue
        rows = db.execute(select(JobSource, Job).join(Job, Job.id == JobSource.job_id).where(JobSource.source == source, JobSource.source_job_id.like(f"{token}:%"), Job.is_active.is_(True))).all()
        for js, job in rows:
            if js.source_job_id not in ids:
                job.is_active = False
                job.closed_at = utcnow()
                job.link_status = "expired"
                n += 1
    db.commit()
    return n


def match_user(db: Session, user_id: int, profiles=None, ctxs=None, job_ids: list[int] | None = None, days: int = 30) -> dict:
    """(Re)score jobs for a user. Only creates UserJob rows for relevant jobs."""
    if profiles is None:
        profiles = db.scalars(select(JobProfile).where(JobProfile.user_id == user_id, JobProfile.active.is_(True))).all()
    if not profiles:
        return {"matched": 0}
    if ctxs is None:
        base = build_context(db, user_id)
        ctxs = [(p, apply_profile_overrides(copy.deepcopy(base), p.config or {})) for p in profiles]
    q = select(Job).where(Job.is_active.is_(True))
    if job_ids:
        q = q.where(Job.id.in_(job_ids))
    else:
        q = q.where(Job.first_seen_at >= utcnow() - timedelta(days=days))
    jobs = db.scalars(q).all()
    existing = {uj.job_id: uj for uj in db.scalars(select(UserJob).where(UserJob.user_id == user_id)).all()}
    stats = defaultdict(int)
    for job in jobs:
        best = None
        for p, ctx in ctxs:
            cfg = p.config or {}
            fresh_days = int(cfg.get("freshness_days") or 21)
            ref = job.posted_at or job.first_seen_at
            if ref and utcnow() - ref > timedelta(days=fresh_days) and job.id not in existing:
                continue
            if not prefilter(ctx, job, cfg):
                continue
            r = score_job(ctx, job, cfg)
            if best is None or r.rank > best[0].rank:
                best = (r, p)
        uj = existing.get(job.id)
        if best is None:
            # no longer relevant to any active profile (preferences changed):
            # drop untouched feed entries, demote ones the user interacted with
            if uj is not None and uj.status == "discovered":
                has_attempts = db.scalar(select(ApplicationAttempt.id).where(ApplicationAttempt.user_job_id == uj.id).limit(1))
                if not uj.starred and uj.resume_version_id is None and not uj.queued_for_apply and not uj.notes and not has_attempts:
                    db.delete(uj)
                    stats["removed"] += 1
                elif uj.recommendation != "skip":
                    m = dict(uj.match or {})
                    m["preference_issues"] = list(m.get("preference_issues") or []) + ["No longer matches your active job profiles"]
                    uj.match, uj.recommendation, uj.rank_score = m, "skip", (uj.rank_score or 0) - 40
            continue
        r, p = best
        if uj is None:
            uj = UserJob(user_id=user_id, job_id=job.id, status="discovered")
            db.add(uj)
            stats["new_matches"] += 1
        uj.job_profile_id = p.id
        uj.score = r.score
        uj.rank_score = r.rank
        uj.eligibility = r.eligibility
        uj.recommendation = r.recommendation
        uj.match = r.as_dict()
        uj.matched_at = utcnow()
        stats["matched"] += 1
        if r.recommendation == "apply":
            stats["apply_recommended"] += 1
    db.commit()
    return dict(stats)


def ingest_for_user(db: Session, user_id: int, raws: list[RawJob], source_label: str = "email_alerts") -> dict:
    """Store + analyse + match leads that arrived outside a hunt (job-alert e-mails, manual URL)."""
    profiles = db.scalars(select(JobProfile).where(JobProfile.user_id == user_id, JobProfile.active.is_(True))).all()
    base_ctx = build_context(db, user_id)
    ctxs = [(p, apply_profile_overrides(copy.deepcopy(base_ctx), p.config or {})) for p in profiles]
    touched, stats = [], defaultdict(int)
    for raw in raws:
        if not raw.title:
            continue
        if ctxs:
            tmp = type("T", (), {})()
            tmp.title, tmp.company_name, tmp.description = raw.title, raw.company, raw.description or ""
            tmp.job_type = infer_job_type(raw.title, raw.job_type, raw.description)
            tmp.location, tmp.country = raw.location or "", infer_country(raw.location, raw.country)
            tmp.workplace = infer_workplace(raw.location, raw.title, raw.description, raw.workplace)
            tmp.requirements = {"required_skills": []}
            if not any(prefilter(c, tmp, p.config or {}) for p, c in ctxs):
                stats["irrelevant"] += 1
                continue
        comp = get_or_create_company(db, raw.company) if raw.company else None
        job, is_new, changed = upsert(db, raw, comp)
        stats["new_jobs" if is_new else "seen"] += 1
        if is_new or changed or not job.requirements:
            analyse(job, use_ai=False)
        touched.append(job.id)
    db.commit()
    _mark(db, source_label, True, len(raws))
    if touched and profiles:
        stats.update(match_user(db, user_id, profiles, ctxs, job_ids=list(dict.fromkeys(touched))))
    return dict(stats)
