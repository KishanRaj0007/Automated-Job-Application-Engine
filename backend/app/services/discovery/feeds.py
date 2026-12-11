"""Search-based discovery sources (public/free APIs and allowed listing pages).

Each source function takes (queries, locations, cfg) and returns RawJobs.
`SOURCES` describes them for the admin panel. Sources flagged `optin` access
sites whose terms discourage automated access; they are OFF by default and
only an admin can enable them (see docs/LIMITATIONS.md)."""
from __future__ import annotations

import html as htmlmod
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

from bs4 import BeautifulSoup

from ..settings_store import get_setting
from .base import RawJob, SourceError, get, html_to_text, parse_dt, post, relative_posted

_now = lambda: datetime.now(timezone.utc).replace(tzinfo=None)  # noqa: E731


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ---------------------------------------------------------------------------
# Remote-job APIs (all free, public, attribution = we always link the source)
# ---------------------------------------------------------------------------
def remotive(queries, locations, cfg) -> list[RawJob]:
    out = []
    for q in queries[:4]:
        r = get("https://remotive.com/api/remote-jobs", params={"search": q, "limit": 60})
        r.raise_for_status()
        for j in r.json().get("jobs", []):
            out.append(RawJob(
                source="remotive", source_job_id=str(j["id"]), title=j.get("title", ""), company=j.get("company_name", ""),
                location=j.get("candidate_required_location") or "Remote", description=html_to_text(j.get("description", "")),
                apply_url=j.get("url", ""), url=j.get("url", ""), posted_at=parse_dt(j.get("publication_date")),
                job_type=j.get("job_type", ""), workplace="remote", salary_text=j.get("salary", "") or "",
            ))
        time.sleep(1.0)
    return out


def jobicy(queries, locations, cfg) -> list[RawJob]:
    out = []
    geos = [""]
    if any("india" in l.lower() for l in locations):
        geos = ["india", ""]
    for q in queries[:3]:
        for geo in geos:
            params = {"count": 50, "tag": q}
            if geo:
                params["geo"] = geo
            r = get("https://jobicy.com/api/v2/remote-jobs", params=params)
            if r.status_code >= 400:
                continue
            for j in r.json().get("jobs", []) or []:
                out.append(RawJob(
                    source="jobicy", source_job_id=str(j["id"]), title=htmlmod.unescape(j.get("jobTitle", "")),
                    company=htmlmod.unescape(j.get("companyName", "")), location=j.get("jobGeo") or "Remote",
                    description=html_to_text(j.get("jobDescription", "")), apply_url=j.get("url", ""), url=j.get("url", ""),
                    posted_at=parse_dt(j.get("pubDate")), deadline=parse_dt(j.get("expiryDate")),
                    job_type=", ".join(j.get("jobType") or []) if isinstance(j.get("jobType"), list) else str(j.get("jobType") or ""),
                    workplace="remote", experience_text=j.get("jobLevel", ""),
                    salary_min=j.get("annualSalaryMin"), salary_max=j.get("annualSalaryMax"), salary_currency=j.get("salaryCurrency", "") or "", salary_period="year" if j.get("annualSalaryMin") else "",
                ))
            time.sleep(1.0)
    return out


def himalayas(queries, locations, cfg) -> list[RawJob]:
    out = []
    for q in queries[:3]:
        r = get("https://himalayas.app/jobs/api/search", params={"q": q})
        if r.status_code >= 400:
            continue
        for j in r.json().get("jobs", []) or []:
            restr = j.get("locationRestrictions") or []
            out.append(RawJob(
                source="himalayas", source_job_id=j.get("guid") or j.get("applicationLink", ""), title=j.get("title", ""),
                company=j.get("companyName", ""), location=("Remote (" + ", ".join(restr[:6]) + ")") if restr else "Remote (Worldwide)",
                description=html_to_text(j.get("description", "")), apply_url=j.get("applicationLink", ""), url=j.get("guid", ""),
                posted_at=parse_dt(int(j["pubDate"])) if str(j.get("pubDate", "")).isdigit() else parse_dt(j.get("pubDate")),
                deadline=parse_dt(int(j["expiryDate"])) if str(j.get("expiryDate", "")).isdigit() else None,
                job_type=j.get("employmentType", ""), workplace="remote", experience_text=", ".join(j.get("seniority") or []),
                salary_min=j.get("minSalary"), salary_max=j.get("maxSalary"), salary_currency=j.get("currency") or "", salary_period="year" if j.get("minSalary") else "",
                extra={"countries": restr},
            ))
        time.sleep(1.0)
    return out


def remoteok(queries, locations, cfg) -> list[RawJob]:
    out = []
    for q in queries[:3]:
        tag = _slug(q.split()[0]) if q else ""
        r = get("https://remoteok.com/api", params={"tag": tag} if tag else None)
        if r.status_code >= 400:
            continue
        for j in r.json()[1:]:
            out.append(RawJob(
                source="remoteok", source_job_id=str(j.get("id")), title=j.get("position", ""), company=j.get("company", ""),
                location=j.get("location") or "Remote", description=html_to_text(j.get("description", "")),
                apply_url=j.get("apply_url") or j.get("url", ""), url=j.get("url", ""), posted_at=parse_dt(j.get("date")),
                workplace="remote", salary_min=j.get("salary_min") or None, salary_max=j.get("salary_max") or None, salary_currency="USD" if j.get("salary_min") else "", salary_period="year" if j.get("salary_min") else "",
            ))
        time.sleep(1.5)
    return out


def arbeitnow(queries, locations, cfg) -> list[RawJob]:
    out = []
    for page in (1, 2):
        r = get("https://www.arbeitnow.com/api/job-board-api", params={"page": page})
        if r.status_code >= 400:
            break
        for j in r.json().get("data", []):
            out.append(RawJob(
                source="arbeitnow", source_job_id=j.get("slug", ""), title=j.get("title", ""), company=j.get("company_name", ""),
                location=j.get("location", ""), description=html_to_text(j.get("description", "")), apply_url=j.get("url", ""),
                url=j.get("url", ""), posted_at=parse_dt(j.get("created_at")), workplace="remote" if j.get("remote") else "",
                job_type=", ".join(j.get("job_types") or []), country="Germany",
            ))
    return out


def hn_hiring(queries, locations, cfg) -> list[RawJob]:
    """Latest 'Ask HN: Who is hiring?' thread – top-level comments are postings."""
    r = get("https://hn.algolia.com/api/v1/search_by_date", params={"tags": "story,author_whoishiring", "hitsPerPage": 5})
    r.raise_for_status()
    story = next((h for h in r.json().get("hits", []) if "who is hiring" in h.get("title", "").lower()), None)
    if not story:
        return []
    r = get(f"https://hn.algolia.com/api/v1/items/{story['objectID']}")
    r.raise_for_status()
    out = []
    for c in r.json().get("children", []):
        raw_html = re.sub(r"(?i)<p>|<br\s*/?>", "\n", c.get("text") or "")
        text = html_to_text(raw_html)
        if not text or len(text) < 80:
            continue
        first = text.strip().split("\n", 1)[0]
        parts = [p.strip() for p in re.split(r"\s*\|\s*", first) if p.strip() and not re.match(r"https?://", p.strip())]
        if len(parts) < 2 or len(parts[0]) > 80:
            continue
        company = re.sub(r"\s*\(.*?\)\s*$", "", parts[0])[:120] or parts[0][:120]
        role = next((p for p in parts[1:] if re.search(r"engineer|developer|scientist|designer|manager|intern|analyst|\bsre\b|devops|programmer|architect|researcher|\bswe\b", p, re.I)), "")
        if not role or len(role) > 140:
            continue  # not a parsable job header
        loc = next((p for p in parts[1:] if p is not role and re.search(r"remote|onsite|on-site|hybrid|[A-Z][a-z]+, ?[A-Z]{2}\b|india|london|berlin|bangalore|bengaluru|new york|\bsf\b|san francisco|\bnyc\b|europe|\busa?\b|\buk\b|canada|anywhere|worldwide", p, re.I)), "")
        link = re.search(r"https?://\S+", text)
        out.append(RawJob(
            source="hn_hiring", source_job_id=str(c["id"]), title=role[:200], company=company, location=loc[:200],
            description=text, apply_url=link.group(0).rstrip(").,") if link else f"https://news.ycombinator.com/item?id={c['id']}",
            url=f"https://news.ycombinator.com/item?id={c['id']}", posted_at=parse_dt(c.get("created_at")),
            workplace="remote" if re.search(r"\bremote\b", first, re.I) else "",
        ))
    return out


# ---------------------------------------------------------------------------
# Free-key APIs with strong India coverage
# ---------------------------------------------------------------------------
def adzuna(queries, locations, cfg) -> list[RawJob]:
    app_id, app_key = get_setting("adzuna_app_id"), get_setting("adzuna_app_key")
    if not (app_id and app_key):
        raise SourceError("Adzuna keys not configured (free at developer.adzuna.com)")
    country = cfg.get("country", "in")
    max_days = int(cfg.get("max_days_old", 3))
    out = []
    locs = [l for l in locations if l and l.lower() not in ("remote", "india", "anywhere")][:3] or [""]
    for q in queries[:4]:
        for loc in locs:
            params = {"app_id": app_id, "app_key": app_key, "what": q, "results_per_page": 50, "sort_by": "date", "max_days_old": max_days, "content-type": "application/json"}
            if loc:
                params["where"] = loc
            r = get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", params=params)
            if r.status_code == 401:
                raise SourceError("Adzuna rejected the API key")
            if r.status_code >= 400:
                continue
            for j in r.json().get("results", []):
                out.append(RawJob(
                    source="adzuna", source_job_id=str(j.get("id")), title=html_to_text(j.get("title", "")),
                    company=(j.get("company") or {}).get("display_name", ""), location=(j.get("location") or {}).get("display_name", ""),
                    description=html_to_text(j.get("description", "")), apply_url=j.get("redirect_url", ""), url=j.get("redirect_url", ""),
                    posted_at=parse_dt(j.get("created")), job_type=(j.get("contract_time") or "").replace("_", " "),
                    salary_min=j.get("salary_min"), salary_max=j.get("salary_max"), salary_currency="INR" if country == "in" else "",
                    salary_period="year" if j.get("salary_min") else "", country=country.upper(), needs_detail=False,
                    extra={"truncated_description": True},
                ))
            time.sleep(1.2)
    return out


def jooble(queries, locations, cfg) -> list[RawJob]:
    key = get_setting("jooble_api_key")
    if not key:
        raise SourceError("Jooble key not configured (free at jooble.org/api/about)")
    out = []
    locs = [l for l in locations if l and l.lower() not in ("remote", "anywhere")][:3] or ["India"]
    for q in queries[:4]:
        for loc in locs:
            r = post(f"https://jooble.org/api/{key}", json={"keywords": q, "location": loc, "page": "1"})
            if r.status_code >= 400:
                continue
            for j in r.json().get("jobs", []):
                out.append(RawJob(
                    source="jooble", source_job_id=str(j.get("id")), title=html_to_text(j.get("title", "")), company=j.get("company", ""),
                    location=j.get("location", ""), description=html_to_text(j.get("snippet", "")), apply_url=j.get("link", ""),
                    url=j.get("link", ""), posted_at=parse_dt(j.get("updated")), job_type=j.get("type", ""), salary_text=j.get("salary", ""),
                    extra={"truncated_description": True},
                ))
            time.sleep(1.0)
    return out


# ---------------------------------------------------------------------------
# Internshala – public listing pages only (robots.txt allows these; detail
# pages and query strings are disallowed, so we never request them).
# ---------------------------------------------------------------------------
def internshala(queries, locations, cfg) -> list[RawJob]:
    out = []
    kinds = cfg.get("kinds") or ["internships", "jobs"]
    cities = [l for l in locations if l and l.lower() not in ("india", "anywhere", "remote", "hybrid", "onsite")][:2]
    for q in queries[:4]:
        slug = _slug(q)
        urls = []
        if "internships" in kinds:
            urls.append(f"https://internshala.com/internships/{slug}-internship/")
            urls.append(f"https://internshala.com/internships/work-from-home-{slug}-internships/")
            urls += [f"https://internshala.com/internships/{slug}-internship-in-{_slug(c)}/" for c in cities]
        if "jobs" in kinds:
            urls.append(f"https://internshala.com/jobs/{slug}-jobs/")
            urls += [f"https://internshala.com/jobs/{slug}-jobs-in-{_slug(c)}/" for c in cities]
        for u in urls:
            r = get(u)
            if r.status_code >= 400:
                continue
            out.extend(_parse_internshala(r.text))
            time.sleep(2.0)
    return out


def _parse_internshala(html: str) -> list[RawJob]:
    soup = BeautifulSoup(html, "lxml")
    out = []
    for c in soup.select(".individual_internship[internshipid]"):
        jid = c.get("internshipid")
        href = c.get("data-href") or ""
        title_el = c.select_one(".job-internship-name") or c.select_one("h3")
        comp_el = c.select_one(".company-name")
        if not title_el or not comp_el:
            continue
        loc = c.select_one(".locations")
        stipend = c.select_one(".stipend") or c.select_one(".salary")
        row1 = [x.get_text(" ", strip=True) for x in c.select(".detail-row-1 .row-1-item")]
        posted = c.select_one(".status-success, .status-inactive, .status-info, .color-labels")
        about = c.select_one(".about_job .text")
        skills = [s.get_text(strip=True) for s in c.select(".job_skill")]
        etype = c.get("employment_type") or "internship"
        out.append(RawJob(
            source="internshala", source_job_id=str(jid), title=title_el.get_text(" ", strip=True),
            company=comp_el.get_text(" ", strip=True), location=loc.get_text(" ", strip=True) if loc else "",
            description=((about.get_text(" ", strip=True) if about else "") + ("\nSkills: " + ", ".join(skills) if skills else "") + ("\nDetails: " + " | ".join(row1) if row1 else "")).strip(),
            apply_url="https://internshala.com" + href if href.startswith("/") else href,
            url="https://internshala.com" + href if href.startswith("/") else href,
            posted_at=relative_posted(posted.get_text(" ", strip=True)) if posted else None,
            job_type="internship" if etype == "internship" else "full_time",
            workplace="remote" if loc and "work from home" in loc.get_text().lower() else "",
            salary_text=stipend.get_text(" ", strip=True) if stipend else "", country="IN",
            extra={"skills": skills, "row": row1, "truncated_description": True},
        ))
    return out


# ---------------------------------------------------------------------------
# LinkedIn guest search (OPT-IN). Uses the public, logged-out job search
# endpoint with f_TPR=r<seconds> (the "freshness window" trick) and sorts by
# date. LinkedIn's terms prohibit automated access and its robots.txt
# disallows it; requests are paced and stop at the first 429. Off by default.
# ---------------------------------------------------------------------------
def linkedin(queries, locations, cfg) -> list[RawJob]:
    window = int(cfg.get("window_seconds", 86400))
    out = []
    locs = locations[:2] or ["India"]
    filters = cfg.get("filters", {})
    for q in queries[:3]:
        for loc in locs:
            for start in (0, 25):
                params = {"keywords": q, "location": loc, "f_TPR": f"r{window}", "sortBy": "DD", "start": start}
                if filters.get("f_E"):
                    params["f_E"] = filters["f_E"]
                if filters.get("f_JT"):
                    params["f_JT"] = filters["f_JT"]
                if filters.get("f_WT"):
                    params["f_WT"] = filters["f_WT"]
                r = get("https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search", params=params, retries=0)
                if r.status_code == 429:
                    raise SourceError("LinkedIn rate-limited this server's IP (HTTP 429). Use e-mail job alerts or run the worker from a home connection.")
                if r.status_code >= 400 or not r.text.strip():
                    break
                soup = BeautifulSoup(r.text, "lxml")
                cards = soup.select("li")
                for li in cards:
                    card = li.select_one("[data-entity-urn]")
                    if not card:
                        continue
                    jid = card["data-entity-urn"].rsplit(":", 1)[-1]
                    t = li.select_one(".base-search-card__title")
                    comp = li.select_one(".base-search-card__subtitle")
                    locel = li.select_one(".job-search-card__location")
                    tm = li.select_one("time")
                    link = li.select_one("a.base-card__full-link")
                    out.append(RawJob(
                        source="linkedin", source_job_id=jid, title=t.get_text(strip=True) if t else "",
                        company=comp.get_text(strip=True) if comp else "", location=locel.get_text(strip=True) if locel else loc,
                        apply_url=f"https://www.linkedin.com/jobs/view/{jid}/", url=(link.get("href", "").split("?")[0] if link else f"https://www.linkedin.com/jobs/view/{jid}/"),
                        posted_at=parse_dt(tm.get("datetime")) if tm and tm.get("datetime") else None,
                        needs_detail=True, ats="linkedin", ats_ref={"id": jid},
                    ))
                if len(cards) < 10:
                    break
                time.sleep(3.0)
            time.sleep(3.0)
    return out


def linkedin_detail(job: RawJob) -> RawJob:
    r = get(f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job.ats_ref['id']}", retries=0)
    if r.status_code == 200:
        soup = BeautifulSoup(r.text, "lxml")
        d = soup.select_one(".show-more-less-html__markup") or soup.select_one(".description__text")
        if d:
            job.description = html_to_text(str(d))
        crit = {(li.select_one("h3").get_text(strip=True) if li.select_one("h3") else ""): (li.select_one("span").get_text(strip=True) if li.select_one("span") else "") for li in soup.select(".description__job-criteria-item")}
        job.job_type = crit.get("Employment type", job.job_type)
        job.experience_text = crit.get("Seniority level", "")
        ext = soup.select_one("a.apply-button[href], code#applyUrl")
        if ext is not None:
            raw = ext.get("href") or ext.string or ""
            m = re.search(r"url=([^&\"]+)", raw)
            if m:
                from urllib.parse import unquote
                job.apply_url = unquote(m.group(1))
        job.needs_detail = False
    elif r.status_code == 429:
        raise SourceError("LinkedIn rate limit")
    return job


SOURCES: dict[str, dict] = {
    "remotive": {"fn": remotive, "label": "Remotive (remote jobs API)", "default": True, "kind": "search", "optin": False, "remote_only": True, "min_interval_h": 6},
    "jobicy": {"fn": jobicy, "label": "Jobicy (remote jobs API)", "default": True, "kind": "search", "optin": False, "remote_only": True, "min_interval_h": 6},
    "himalayas": {"fn": himalayas, "label": "Himalayas (remote jobs API)", "default": True, "kind": "search", "optin": False, "remote_only": True, "min_interval_h": 6},
    "remoteok": {"fn": remoteok, "label": "Remote OK API", "default": True, "kind": "search", "optin": False, "remote_only": True, "min_interval_h": 6},
    "arbeitnow": {"fn": arbeitnow, "label": "Arbeitnow (Europe)", "default": False, "kind": "feed", "optin": False, "min_interval_h": 6},
    "hn_hiring": {"fn": hn_hiring, "label": "Hacker News – Who is hiring", "default": True, "kind": "feed", "optin": False, "min_interval_h": 12},
    "internshala": {"fn": internshala, "label": "Internshala listings (India)", "default": True, "kind": "search", "optin": False, "min_interval_h": 4},
    "adzuna": {"fn": adzuna, "label": "Adzuna API (free key, India)", "default": True, "kind": "search", "optin": False, "needs_key": "adzuna_app_id", "min_interval_h": 3},
    "jooble": {"fn": jooble, "label": "Jooble API (free key, India)", "default": True, "kind": "search", "optin": False, "needs_key": "jooble_api_key", "min_interval_h": 3},
    "linkedin": {"fn": linkedin, "label": "LinkedIn guest search (opt-in)", "default": False, "kind": "search", "optin": True, "min_interval_h": 2},
}

DETAIL_FNS = {"linkedin": linkedin_detail}
