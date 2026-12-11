"""Public ATS job-board APIs (official, unauthenticated, designed for job
listings). This is the most reliable and freshest discovery channel: postings
appear here the moment a company publishes them, with exact timestamps."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

from .base import RawJob, SourceError, get, html_to_text, parse_dt, post, relative_posted


# ---------------------------------------------------------------------------
# Greenhouse
# ---------------------------------------------------------------------------
def greenhouse(token: str, company: str = "", **_) -> list[RawJob]:
    r = get(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs", params={"content": "true"})
    if r.status_code == 404:
        raise SourceError(f"Greenhouse board '{token}' not found")
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        loc = (j.get("location") or {}).get("name", "")
        meta = {m.get("name", "").lower(): m.get("value") for m in (j.get("metadata") or []) if isinstance(m, dict)}
        out.append(RawJob(
            source="greenhouse", source_job_id=f"{token}:{j['id']}", title=j.get("title", "").strip(),
            company=j.get("company_name") or company or token, location=loc,
            description=html_to_text(j.get("content", "")),
            apply_url=f"https://job-boards.greenhouse.io/{token}/jobs/{j['id']}",
            url=j.get("absolute_url") or f"https://job-boards.greenhouse.io/{token}/jobs/{j['id']}",
            posted_at=parse_dt(j.get("first_published")) or parse_dt(j.get("updated_at")),
            updated_at=parse_dt(j.get("updated_at")),
            deadline=parse_dt(j.get("application_deadline")),
            ats="greenhouse", ats_ref={"board": token, "id": j["id"]},
            company_ats="greenhouse", company_token=token,
            job_type=str(meta.get("employment type") or meta.get("job type") or ""),
        ))
    return out


# ---------------------------------------------------------------------------
# Lever
# ---------------------------------------------------------------------------
def lever(token: str, company: str = "", eu: bool = False, **_) -> list[RawJob]:
    host = "api.eu.lever.co" if eu else "api.lever.co"
    r = get(f"https://{host}/v0/postings/{token}", params={"mode": "json"})
    if r.status_code == 404:
        raise SourceError(f"Lever board '{token}' not found")
    r.raise_for_status()
    out = []
    for j in r.json():
        cats = j.get("categories") or {}
        lists = "\n".join(f"{l.get('text', '')}\n{html_to_text(l.get('content', ''))}" for l in (j.get("lists") or []))
        desc = "\n\n".join(x for x in [j.get("descriptionPlain") or html_to_text(j.get("description", "")), lists, j.get("additionalPlain", "")] if x)
        sal = j.get("salaryRange") or {}
        out.append(RawJob(
            source="lever", source_job_id=f"{token}:{j['id']}", title=j.get("text", "").strip(),
            company=company or token, location=cats.get("location") or ", ".join(cats.get("allLocations") or []),
            description=desc, apply_url=j.get("applyUrl") or (j.get("hostedUrl", "") + "/apply"), url=j.get("hostedUrl", ""),
            posted_at=parse_dt(j.get("createdAt")), job_type=cats.get("commitment", ""),
            workplace=(j.get("workplaceType") or "").replace("unspecified", ""),
            salary_min=sal.get("min"), salary_max=sal.get("max"), salary_currency=sal.get("currency", "") or "",
            salary_period={"per-year-salary": "year", "per-month-salary": "month", "per-hour-wage": "hour"}.get(sal.get("interval", ""), ""),
            ats="lever", ats_ref={"company": token, "id": j["id"], "eu": eu},
            company_ats="lever", company_token=token, country=j.get("country") or "",
        ))
    return out


# ---------------------------------------------------------------------------
# Ashby
# ---------------------------------------------------------------------------
def ashby(token: str, company: str = "", **_) -> list[RawJob]:
    r = get(f"https://api.ashbyhq.com/posting-api/job-board/{token}", params={"includeCompensation": "true"})
    if r.status_code == 404:
        raise SourceError(f"Ashby board '{token}' not found")
    r.raise_for_status()
    out = []
    for j in r.json().get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location") or ""] + [s.get("location", "") for s in (j.get("secondaryLocations") or [])]
        comp = (j.get("compensation") or {}).get("compensationTierSummary") or ""
        addr = ((j.get("address") or {}).get("postalAddress") or {})
        out.append(RawJob(
            source="ashby", source_job_id=f"{token}:{j['id']}", title=(j.get("title") or "").strip(),
            company=company or token, location=" / ".join(l for l in locs if l),
            description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", "")),
            apply_url=j.get("applyUrl") or j.get("jobUrl", ""), url=j.get("jobUrl", ""),
            posted_at=parse_dt(j.get("publishedAt")), job_type=j.get("employmentType", ""),
            workplace=(j.get("workplaceType") or ("Remote" if j.get("isRemote") else "")),
            salary_text=comp, ats="ashby", ats_ref={"org": token, "id": j["id"]},
            company_ats="ashby", company_token=token, country=addr.get("addressCountry", ""),
        ))
    return out


# ---------------------------------------------------------------------------
# SmartRecruiters (list is light; description fetched lazily for candidates)
# ---------------------------------------------------------------------------
def smartrecruiters(token: str, company: str = "", country: str = "", **_) -> list[RawJob]:
    out = []
    offset = 0
    while offset < 400:
        params = {"limit": 100, "offset": offset}
        if country:
            params["country"] = country
        r = get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings", params=params)
        if r.status_code == 404:
            raise SourceError(f"SmartRecruiters company '{token}' not found")
        r.raise_for_status()
        d = r.json()
        for j in d.get("content", []):
            loc = j.get("location") or {}
            out.append(RawJob(
                source="smartrecruiters", source_job_id=f"{token}:{j['id']}", title=j.get("name", "").strip(),
                company=(j.get("company") or {}).get("name") or company or token,
                location=", ".join(x for x in [loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()] if x),
                apply_url=f"https://jobs.smartrecruiters.com/{token}/{j['id']}",
                url=f"https://jobs.smartrecruiters.com/{token}/{j['id']}",
                posted_at=parse_dt(j.get("releasedDate")),
                job_type=(j.get("typeOfEmployment") or {}).get("label", ""),
                workplace="remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else ""),
                experience_text=(j.get("experienceLevel") or {}).get("label", ""),
                ats="smartrecruiters", ats_ref={"company": token, "id": j["id"]},
                company_ats="smartrecruiters", company_token=token, country=(loc.get("country") or "").upper(),
                needs_detail=True,
            ))
        offset += 100
        if offset >= d.get("totalFound", 0):
            break
    return out


def smartrecruiters_detail(job: RawJob) -> RawJob:
    ref = job.ats_ref
    r = get(f"https://api.smartrecruiters.com/v1/companies/{ref['company']}/postings/{ref['id']}")
    if r.status_code == 200:
        d = r.json()
        secs = ((d.get("jobAd") or {}).get("sections") or {})
        parts = []
        for key in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"):
            s = secs.get(key) or {}
            if s.get("text"):
                parts.append(f"{s.get('title', '')}\n{html_to_text(s['text'])}")
        job.description = "\n\n".join(parts)
        job.apply_url = d.get("applyUrl") or job.apply_url
        job.needs_detail = False
    return job


# ---------------------------------------------------------------------------
# Workable
# ---------------------------------------------------------------------------
def workable(token: str, company: str = "", **_) -> list[RawJob]:
    r = post(f"https://apply.workable.com/api/v3/accounts/{token}/jobs", json={"query": "", "location": [], "department": [], "worktype": [], "remote": []})
    if r.status_code == 404:
        raise SourceError(f"Workable account '{token}' not found")
    r.raise_for_status()
    out = []
    for j in r.json().get("results", []):
        loc = j.get("location") or {}
        out.append(RawJob(
            source="workable", source_job_id=f"{token}:{j.get('shortcode')}", title=(j.get("title") or "").strip(),
            company=company or token, location=", ".join(x for x in [loc.get("city"), loc.get("region"), loc.get("country")] if x),
            apply_url=f"https://apply.workable.com/{token}/j/{j.get('shortcode')}/apply/",
            url=f"https://apply.workable.com/{token}/j/{j.get('shortcode')}/",
            posted_at=parse_dt(j.get("published")), job_type=j.get("type", ""),
            workplace="remote" if j.get("remote") else (j.get("workplace") or ""),
            ats="workable", ats_ref={"account": token, "shortcode": j.get("shortcode")},
            company_ats="workable", company_token=token, country=loc.get("countryCode", ""), needs_detail=True,
        ))
    return out


def workable_detail(job: RawJob) -> RawJob:
    ref = job.ats_ref
    r = get(f"https://apply.workable.com/api/v2/accounts/{ref['account']}/jobs/{ref['shortcode']}")
    if r.status_code == 200:
        d = r.json()
        job.description = "\n\n".join(html_to_text(d.get(k, "")) for k in ("description", "requirements", "benefits") if d.get(k))
        job.needs_detail = False
    return job


# ---------------------------------------------------------------------------
# Recruitee
# ---------------------------------------------------------------------------
def recruitee(token: str, company: str = "", **_) -> list[RawJob]:
    r = get(f"https://{token}.recruitee.com/api/offers/")
    if r.status_code == 404:
        raise SourceError(f"Recruitee company '{token}' not found")
    r.raise_for_status()
    out = []
    for j in r.json().get("offers", []):
        out.append(RawJob(
            source="recruitee", source_job_id=f"{token}:{j['id']}", title=(j.get("title") or "").strip(),
            company=j.get("company_name") or company or token, location=j.get("location") or ", ".join(x for x in [j.get("city"), j.get("country")] if x),
            description=html_to_text((j.get("description") or "") + (j.get("requirements") or "")),
            apply_url=j.get("careers_apply_url") or j.get("careers_url", ""), url=j.get("careers_url", ""),
            posted_at=parse_dt(j.get("published_at") or j.get("created_at")), job_type=j.get("employment_type_code", ""),
            workplace="remote" if j.get("remote") else ("hybrid" if j.get("hybrid") else ""),
            salary_text=str((j.get("salary") or {}).get("min") or "") if j.get("salary") else "",
            ats="recruitee", ats_ref={"company": token, "id": j["id"]}, company_ats="recruitee", company_token=token,
            country=j.get("country_code", ""),
        ))
    return out


# ---------------------------------------------------------------------------
# Workday (public CXS endpoint behind every *.myworkdayjobs.com career site)
# ---------------------------------------------------------------------------
def workday(token: str, company: str = "", search: list[str] | None = None, max_pages: int = 3, **extra) -> list[RawJob]:
    # token: "tenant|wdN|site"
    tenant, wd, site = token.split("|")
    base = f"https://{tenant}.{wd}.myworkdayjobs.com"
    out: dict[str, RawJob] = {}
    queries = search or [""]
    for q in queries[:4]:
        for page in range(max_pages):
            r = post(f"{base}/wday/cxs/{tenant}/{site}/jobs", json={"appliedFacets": {}, "limit": 20, "offset": page * 20, "searchText": q}, headers={"Accept": "application/json", "Content-Type": "application/json"})
            if r.status_code >= 400 or "application/json" not in r.headers.get("content-type", ""):
                raise SourceError(f"Workday site {tenant}/{site} unavailable (HTTP {r.status_code})")
            d = r.json()
            posts = d.get("jobPostings", [])
            for j in posts:
                path = j.get("externalPath", "")
                if not path or path in out:
                    continue
                out[path] = RawJob(
                    source="workday", source_job_id=f"{tenant}:{path.rsplit('_', 1)[-1]}", title=(j.get("title") or "").strip(),
                    company=company or tenant.title(), location=j.get("locationsText", ""),
                    apply_url=f"{base}/{site}{path}", url=f"{base}/{site}{path}",
                    posted_at=relative_posted(j.get("postedOn", "")),
                    ats="workday", ats_ref={"tenant": tenant, "wd": wd, "site": site, "path": path},
                    company_ats="workday", company_token=token, needs_detail=True,
                    extra={"posted_text": j.get("postedOn", "")},
                )
            if len(posts) < 20:
                break
    return list(out.values())


def workday_detail(job: RawJob) -> RawJob:
    ref = job.ats_ref
    base = f"https://{ref['tenant']}.{ref['wd']}.myworkdayjobs.com"
    r = get(f"{base}/wday/cxs/{ref['tenant']}/{ref['site']}{ref['path']}", headers={"Accept": "application/json"})
    if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
        info = r.json().get("jobPostingInfo") or {}
        job.description = html_to_text(info.get("jobDescription", ""))
        job.location = info.get("location") or job.location
        job.job_type = info.get("timeType", "") or job.job_type
        job.posted_at = parse_dt(info.get("startDate")) or job.posted_at
        job.deadline = parse_dt(info.get("endDate"))
        job.country = ((info.get("country") or {}).get("descriptor") or "")
        job.needs_detail = False
    return job


BOARD_FETCHERS = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
    "workable": workable,
    "recruitee": recruitee,
    "workday": workday,
}
DETAIL_FETCHERS = {
    "smartrecruiters": smartrecruiters_detail,
    "workable": workable_detail,
    "workday": workday_detail,
}


# ---------------------------------------------------------------------------
# ATS detection from a careers URL (or its HTML)
# ---------------------------------------------------------------------------
_URL_PATTERNS = [
    ("greenhouse", r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([A-Za-z0-9_\-]+)"),
    ("greenhouse", r"greenhouse\.io/embed/job_board(?:/js)?\?for=([A-Za-z0-9_\-]+)"),
    ("lever", r"jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9_\-.]+)"),
    ("ashby", r"jobs\.ashbyhq\.com/([A-Za-z0-9_\-.%]+)"),
    ("smartrecruiters", r"(?:careers|jobs)\.smartrecruiters\.com/([A-Za-z0-9_\-]+)"),
    ("workable", r"apply\.workable\.com/([A-Za-z0-9_\-]+)"),
    ("workable", r"([A-Za-z0-9_\-]+)\.workable\.com"),
    ("recruitee", r"([A-Za-z0-9_\-]+)\.recruitee\.com"),
    ("workday", r"([A-Za-z0-9_\-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_\-]+)"),
]


def detect_ats_from_text(text: str) -> tuple[str, str, dict] | None:
    for ats, pat in _URL_PATTERNS:
        m = re.search(pat, text or "")
        if m:
            if ats == "workday":
                return ats, f"{m.group(1)}|{m.group(2)}|{m.group(3)}", {}
            tok = m.group(1)
            if tok.lower() in ("embed", "api", "v1", "www", "jobs", "careers"):
                continue
            extra = {"eu": True} if ats == "lever" and "eu.lever" in m.group(0) else {}
            return ats, tok, extra
    return None


def detect_ats(url: str) -> tuple[str, str, dict] | None:
    """Detect the ATS behind a careers page. Falls back to fetching the page
    and looking for an embedded board."""
    hit = detect_ats_from_text(url)
    if hit:
        return hit
    q = parse_qs(urlparse(url).query)
    if "gh_jid" in q or "gh_src" in q:
        pass  # Greenhouse embed on a company site -> inspect HTML
    try:
        r = get(url, retries=1)
    except SourceError:
        return None
    if r.status_code >= 400:
        return None
    hit = detect_ats_from_text(r.text)
    if hit:
        return hit
    return None
