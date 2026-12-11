"""Job-alert e-mails (LinkedIn, Naukri, Indeed, Internshala, Glassdoor, foundit, …)
-> job leads. This is the compliant way to get listings from platforms that
forbid scraping: you subscribe to their alerts and we read your own inbox."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, unquote, urlparse

from bs4 import BeautifulSoup

from ..discovery.base import RawJob

PATTERNS = [
    ("linkedin", re.compile(r"linkedin\.com/(?:comm/)?jobs/view/(\d+)", re.I), "https://www.linkedin.com/jobs/view/{id}/"),
    ("naukri", re.compile(r"naukri\.com/job-listings-([\w\-]+?)-(\d{6,})", re.I), None),
    ("indeed", re.compile(r"indeed\.[a-z.]+/(?:rc/clk|viewjob|pagead/clk|m/basecamp/viewjob)\?[^\"'\s<>]*\bjk=([0-9a-f]{8,})", re.I), "https://in.indeed.com/viewjob?jk={id}"),
    ("internshala", re.compile(r"internshala\.com/(?:internship|job)/detail/([\w\-]+)", re.I), None),
    ("glassdoor", re.compile(r"glassdoor\.[a-z.]+/(?:job-listing|partner/jobListing)[^\"'\s<>]*?(?:jl=|jobListingId=)(\d+)", re.I), None),
    ("foundit", re.compile(r"foundit\.in/job/([\w\-]+?)-(\d{6,})", re.I), None),
    ("instahyre", re.compile(r"instahyre\.com/job-(\d+)-([\w\-]+)", re.I), None),
]

NOISE = re.compile(r"^(view job|apply( now)?|see (all|more)( jobs)?|unsubscribe|manage alerts?|view all|easy apply|actively recruiting|promoted|new|save|share|\d+ (applicants|connections?).*)$", re.I)


def _unwrap(href: str) -> str:
    """Tracking redirects often carry the real URL in a query parameter."""
    try:
        u = urlparse(href)
        for key in ("url", "u", "dest", "destination", "redirect", "target", "q"):
            v = parse_qs(u.query).get(key)
            if v and v[0].startswith("http"):
                return unquote(v[0])
    except Exception:  # noqa: BLE001
        pass
    return href


def _lines_near(a) -> list[str]:
    """Text of the job card that contains this link."""
    node = a
    for _ in range(5):
        if node.parent is None:
            break
        node = node.parent
        txt = node.get_text("\n", strip=True)
        if 20 <= len(txt) <= 600:
            break
    lines = [l.strip() for l in node.get_text("\n", strip=True).split("\n") if l.strip()]
    return [l for l in lines if not NOISE.match(l)][:8]


def parse_alert(html: str, text: str, sender: str, received) -> list[RawJob]:
    jobs: dict[tuple[str, str], RawJob] = {}
    soup = BeautifulSoup(html or "", "lxml") if html else None
    anchors = soup.find_all("a", href=True) if soup else []
    for a in anchors:
        href = _unwrap(a["href"])
        for src, rx, canon in PATTERNS:
            m = rx.search(href)
            if not m:
                continue
            jid = m.group(m.lastindex) if src in ("naukri", "foundit") else m.group(1)
            key = (src, jid)
            title = a.get_text(" ", strip=True)
            near = _lines_near(a)
            if not title or NOISE.match(title) or len(title) > 140:
                title = near[0] if near else ""
            if not title or len(title) < 3:
                continue
            rest = [l for l in near if l != title]
            company = rest[0] if rest else ""
            location = rest[1] if len(rest) > 1 else ""
            if re.search(r"\b(lpa|₹|\$|salary|yrs?|years?)\b", company, re.I) and len(rest) > 1:
                company, location = rest[1], rest[2] if len(rest) > 2 else ""
            url = canon.format(id=jid) if canon else href.split("?")[0]
            prev = jobs.get(key)
            if prev and len(prev.description) >= len(" | ".join(near)):
                continue
            jobs[key] = RawJob(
                source=f"email_{src}", source_job_id=jid, title=title[:300], company=company[:200], location=location[:200],
                url=url, apply_url=url, description=" | ".join(near)[:1500], posted_at=received, needs_detail=False,
                extra={"from_alert": True, "sender": sender[:200]},
            )
            break
    if not jobs and text:
        for src, rx, canon in PATTERNS:
            for m in rx.finditer(text):
                jid = m.group(m.lastindex) if src in ("naukri", "foundit") else m.group(1)
                start = max(0, m.start() - 300)
                ctx = [l.strip() for l in text[start:m.start()].splitlines() if l.strip() and not NOISE.match(l.strip())]
                title = ctx[-3] if len(ctx) >= 3 else (ctx[-1] if ctx else "")
                if not title:
                    continue
                url = canon.format(id=jid) if canon else m.group(0)
                jobs[(src, jid)] = RawJob(source=f"email_{src}", source_job_id=jid, title=title[:300], company=(ctx[-2] if len(ctx) >= 2 else "")[:200],
                                          location="", url=url if url.startswith("http") else "https://" + url, apply_url=url, description="", posted_at=received,
                                          needs_detail=False, extra={"from_alert": True})
    return list(jobs.values())
