"""Generic company career-page monitor for companies without a known ATS.

1. Reads schema.org JobPosting JSON-LD (what Google for Jobs uses) when present.
2. Otherwise tracks job-like links on the page; any new link = a new opening,
   whose page is then fetched for JSON-LD / text.
robots.txt is honoured for every request."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.robotparser
from functools import lru_cache
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from .base import UA, RawJob, SourceError, get, html_to_text, parse_dt

JOB_LINK_RX = re.compile(r"/(job|jobs|careers?|opening|openings|position|positions|vacanc|requisition|opportunit|apply)[/\-_?#]", re.I)
NOT_JOB_RX = re.compile(r"(privacy|cookie|terms|login|sign-?in|blog|press|about|contact|faq|life-at|benefits|culture|team$|#$)", re.I)


@lru_cache(maxsize=256)
def _robots(origin: str) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = get(origin + "/robots.txt", retries=0)
        if r.status_code >= 400:
            return None
        rp.parse(r.text.splitlines())
        return rp
    except SourceError:
        return None


def allowed(url: str) -> bool:
    p = urlparse(url)
    rp = _robots(f"{p.scheme}://{p.netloc}")
    return True if rp is None else rp.can_fetch(UA, url)


def _iter_jsonld(soup: BeautifulSoup):
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except Exception:
            continue
        stack = [data]
        while stack:
            d = stack.pop()
            if isinstance(d, list):
                stack.extend(d)
            elif isinstance(d, dict):
                if "@graph" in d:
                    stack.extend(d["@graph"] if isinstance(d["@graph"], list) else [d["@graph"]])
                t = d.get("@type")
                if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
                    yield d
                for v in d.values():
                    if isinstance(v, (list, dict)) and v is not d.get("@graph"):
                        if isinstance(v, dict) and v.get("@type") == "JobPosting":
                            stack.append(v)
                        elif isinstance(v, list):
                            stack.extend(x for x in v if isinstance(x, dict) and x.get("@type") == "JobPosting")


def _loc(jp: dict) -> tuple[str, str]:
    locs = jp.get("jobLocation") or []
    if isinstance(locs, dict):
        locs = [locs]
    parts, country = [], ""
    for l in locs:
        a = (l or {}).get("address") or {}
        if isinstance(a, str):
            parts.append(a)
            continue
        city = a.get("addressLocality", "")
        region = a.get("addressRegion", "")
        c = a.get("addressCountry", "")
        if isinstance(c, dict):
            c = c.get("name", "")
        country = country or c
        parts.append(", ".join(x for x in (city, region, c) if x))
    if jp.get("jobLocationType") == "TELECOMMUTE":
        parts.append("Remote")
    return " / ".join(p for p in parts if p), country


def jobposting_to_raw(jp: dict, page_url: str, company: str) -> RawJob:
    org = jp.get("hiringOrganization") or {}
    loc, country = _loc(jp)
    sal = jp.get("baseSalary") or {}
    val = sal.get("value") if isinstance(sal, dict) else None
    smin = smax = None
    period = ""
    if isinstance(val, dict):
        smin, smax = val.get("minValue") or val.get("value"), val.get("maxValue") or val.get("value")
        period = {"YEAR": "year", "MONTH": "month", "HOUR": "hour"}.get(str(val.get("unitText", "")).upper(), "")
    ident = jp.get("identifier")
    jid = (ident.get("value") if isinstance(ident, dict) else ident) or jp.get("url") or page_url
    url = jp.get("url") or page_url
    return RawJob(
        source="careers", source_job_id=hashlib.sha1(f"{url}|{jid}".encode()).hexdigest()[:20],
        title=(jp.get("title") or "").strip(), company=(org.get("name") if isinstance(org, dict) else "") or company,
        location=loc, description=html_to_text(jp.get("description", "")), apply_url=url, url=url,
        posted_at=parse_dt(jp.get("datePosted")), deadline=parse_dt(jp.get("validThrough")),
        job_type=", ".join(jp["employmentType"]) if isinstance(jp.get("employmentType"), list) else str(jp.get("employmentType") or ""),
        workplace="remote" if jp.get("jobLocationType") == "TELECOMMUTE" else "",
        salary_min=float(smin) if smin else None, salary_max=float(smax) if smax else None,
        salary_currency=sal.get("currency", "") if isinstance(sal, dict) else "", salary_period=period, country=country or "",
        ats="careers",
    )


def careers_page(url: str, company: str = "", max_links: int = 60, **_) -> list[RawJob]:
    if not allowed(url):
        raise SourceError(f"robots.txt disallows {url}")
    r = get(url)
    if r.status_code >= 400:
        raise SourceError(f"careers page returned HTTP {r.status_code}")
    soup = BeautifulSoup(r.text, "lxml")
    jobs = [jobposting_to_raw(jp, url, company) for jp in _iter_jsonld(soup)]
    if jobs:
        return jobs
    host = urlparse(url).netloc
    seen = set()
    out = []
    for a in soup.find_all("a", href=True):
        href = urljoin(url, a["href"]).split("#")[0]
        text = a.get_text(" ", strip=True)
        if href in seen or not (5 <= len(text) <= 140):
            continue
        if urlparse(href).netloc and urlparse(href).netloc != host and not re.search(r"greenhouse|lever|ashby|workable|smartrecruiters|myworkdayjobs|recruitee|keka|darwinbox|zohorecruit", href):
            continue
        if not JOB_LINK_RX.search(href + "/") or NOT_JOB_RX.search(href) or href.rstrip("/") == url.rstrip("/"):
            continue
        seen.add(href)
        out.append(RawJob(
            source="careers", source_job_id=hashlib.sha1(href.encode()).hexdigest()[:20], title=text, company=company,
            apply_url=href, url=href, ats="careers", needs_detail=True,
        ))
        if len(out) >= max_links:
            break
    return out


def careers_detail(job: RawJob) -> RawJob:
    if not allowed(job.url):
        job.needs_detail = False
        return job
    r = get(job.url, retries=1)
    if r.status_code >= 400:
        job.needs_detail = False
        return job
    soup = BeautifulSoup(r.text, "lxml")
    for jp in _iter_jsonld(soup):
        full = jobposting_to_raw(jp, job.url, job.company)
        full.source_job_id = job.source_job_id
        full.title = full.title or job.title
        return full
    main = soup.find("main") or soup.find("article") or soup.body
    job.description = html_to_text(str(main))[:15000] if main else ""
    job.needs_detail = False
    return job
