from __future__ import annotations

import html as htmlmod
import logging
import random
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from bs4 import BeautifulSoup
from dateutil import parser as dtparser

log = logging.getLogger("venator.discovery")

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 Venator/1.0 (personal job tracker)"


@dataclass
class RawJob:
    source: str
    source_job_id: str
    title: str
    company: str
    location: str = ""
    description: str = ""  # plain text
    apply_url: str = ""
    url: str = ""
    posted_at: datetime | None = None
    updated_at: datetime | None = None
    deadline: datetime | None = None
    job_type: str = ""
    workplace: str = ""
    salary_text: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str = ""
    salary_period: str = ""
    experience_text: str = ""
    ats: str = ""
    ats_ref: dict = field(default_factory=dict)
    company_ats: str = ""
    company_token: str = ""
    country: str = ""
    extra: dict = field(default_factory=dict)
    needs_detail: bool = False


class SourceError(Exception):
    pass


_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            headers={"User-Agent": UA, "Accept": "application/json, text/html;q=0.9, */*;q=0.8", "Accept-Language": "en-US,en;q=0.9"},
            timeout=httpx.Timeout(25.0, connect=10.0),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
        )
    return _client


def get(url: str, *, params: dict | None = None, headers: dict | None = None, retries: int = 2, expect_json: bool = False) -> httpx.Response:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = client().get(url, params=params, headers=headers)
            if r.status_code == 429:
                wait = float(r.headers.get("retry-after", 0) or 0) or (4 * (attempt + 1))
                if attempt < retries and wait <= 30:
                    time.sleep(wait + random.random())
                    continue
                raise SourceError(f"rate limited by {httpx.URL(url).host} (HTTP 429) – backing off")
            if r.status_code >= 500 and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            return r
        except httpx.HTTPError as e:
            last = e
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise SourceError(f"request failed: {last}")


def post(url: str, *, json: Any = None, headers: dict | None = None, retries: int = 1) -> httpx.Response:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = client().post(url, json=json, headers=headers)
            if r.status_code == 429:
                raise SourceError(f"rate limited by {httpx.URL(url).host}")
            if r.status_code >= 500 and attempt < retries:
                time.sleep(2)
                continue
            return r
        except httpx.HTTPError as e:
            last = e
            time.sleep(1.5)
    raise SourceError(f"request failed: {last}")


_BLOCK_TAGS = {"p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "table"}


def html_to_text(html: str) -> str:
    if not html:
        return ""
    if "&lt;" in html and "<" not in html.replace("&lt;", ""):
        html = htmlmod.unescape(html)
    soup = BeautifulSoup(html, "lxml")
    for t in soup(["script", "style", "noscript"]):
        t.decompose()
    for li in soup.find_all("li"):
        li.insert_before("\n• ")
    for tag in soup.find_all(list(_BLOCK_TAGS)):
        tag.insert_after("\n")
    text = soup.get_text()
    text = htmlmod.unescape(text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return "\n".join(l.strip() for l in text.splitlines()).strip()


def parse_dt(v: Any) -> datetime | None:
    if v in (None, "", 0):
        return None
    try:
        if isinstance(v, (int, float)):
            ts = v / 1000 if v > 10_000_000_000 else v
            return datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)
        d = dtparser.parse(str(v))
        if d.tzinfo:
            d = d.astimezone(timezone.utc).replace(tzinfo=None)
        return d
    except Exception:
        return None


def relative_posted(text: str) -> datetime | None:
    """'Posted 3 Days Ago' / '2 weeks ago' / 'Today' / '30+ days ago' -> datetime."""
    t = (text or "").lower()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if not t:
        return None
    if "just now" in t or "today" in t or "few hours" in t or re.search(r"\b\d+\s*(?:hours?|hrs?|minutes?|mins?|h|m)\b", t):
        m = re.search(r"(\d+)\s*(hour|hr|h|minute|min|m)\b", t)
        if m:
            n = int(m.group(1))
            return now - (timedelta(hours=n) if m.group(2).startswith("h") else timedelta(minutes=n))
        return now
    if "yesterday" in t:
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*(day|week|month|year)s?", t)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        days = n * {"day": 1, "week": 7, "month": 30, "year": 365}[unit]
        return now - timedelta(days=days)
    return None
