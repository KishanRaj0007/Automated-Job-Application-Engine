"""Normalisation helpers: company/title cleanup, fingerprints, job type,
workplace, experience, salary, country, deadline."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime

from dateutil import parser as dtparser

from ..parsing.fields import KNOWN_PLACES

_COMPANY_SUFFIX = re.compile(
    r"[,.]?\s*\b(private limited|pvt\.? ltd\.?|pvt|limited|ltd\.?|inc\.?|llc|llp|gmbh|corp\.?|corporation|co\.|company|plc|s\.a\.|ag|bv|technologies private limited|software private limited)\s*$",
    re.I,
)


def norm_company(name: str) -> str:
    n = (name or "").strip().lower()
    n = re.sub(r"\(.*?\)", "", n)
    for _ in range(2):
        n = _COMPANY_SUFFIX.sub("", n).strip()
    n = re.sub(r"[^a-z0-9]+", " ", n).strip()
    return n


_TITLE_SUBS = [
    (r"\bsr\b\.?", "senior"), (r"\bjr\b\.?", "junior"), (r"\bsde\b", "software development engineer"),
    (r"\bswe\b", "software engineer"), (r"\bdev\b", "developer"), (r"\bengg\b", "engineer"), (r"\bmgr\b", "manager"),
    (r"\bi{1,3}\b", ""), (r"\b[1-3]\b", ""), (r"\(.*?\)", ""),
]


def norm_title(title: str) -> str:
    t = (title or "").lower()
    for pat, rep in _TITLE_SUBS:
        t = re.sub(pat, rep, t)
    t = re.sub(r"[^a-z0-9+#]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def primary_city(location: str) -> str:
    low = (location or "").lower()
    if not low:
        return ""
    if "remote" in low and not any(c in low for c in ("bengaluru", "bangalore", "mumbai", "pune", "hyderabad", "delhi", "gurgaon", "gurugram", "noida", "chennai")):
        return "remote"
    for part in re.split(r"[,/|;()\-]", low):
        p = part.strip()
        if p in KNOWN_PLACES and p not in ("india", "usa", "uk", "remote", "hybrid", "onsite", "on-site"):
            return {"bengaluru": "bangalore", "gurugram": "gurgaon", "new delhi": "delhi"}.get(p, p)
    return re.split(r"[,/|;]", low)[0].strip()[:40]


def fingerprint(company: str, title: str, location: str) -> str:
    key = f"{norm_company(company)}|{norm_title(title)}|{primary_city(location)}"
    return hashlib.sha1(key.encode()).hexdigest()[:24]


INDIA_RX = re.compile(r"\b(india|bengaluru|bangalore|mumbai|pune|hyderabad|chennai|kolkata|delhi|gurgaon|gurugram|noida|ahmedabad|jaipur|chandigarh|kochi|indore|coimbatore|trivandrum|thiruvananthapuram|lucknow|bhubaneswar|nagpur|mysore|mysuru|vizag|visakhapatnam|surat|vadodara|goa|mohali|navi mumbai|thane)\b", re.I)


def infer_country(location: str, hint: str = "") -> str:
    h = (hint or "").strip()
    if h:
        up = h.upper()
        if up in ("IN", "IND", "INDIA"):
            return "India"
        if len(up) == 2:
            return {"US": "United States", "GB": "United Kingdom", "UK": "United Kingdom", "DE": "Germany", "CA": "Canada", "SG": "Singapore", "AE": "United Arab Emirates", "AU": "Australia", "NL": "Netherlands", "IE": "Ireland", "FR": "France"}.get(up, up)
        return h
    if INDIA_RX.search(location or ""):
        return "India"
    low = (location or "").lower()
    for k, v in (("united states", "United States"), ("usa", "United States"), (", ca", "United States"), (", ny", "United States"), ("san francisco", "United States"), ("new york", "United States"),
                 ("seattle", "United States"), ("london", "United Kingdom"), ("united kingdom", "United Kingdom"), ("uk", "United Kingdom"), ("germany", "Germany"), ("berlin", "Germany"),
                 ("canada", "Canada"), ("toronto", "Canada"), ("singapore", "Singapore"), ("dubai", "United Arab Emirates"), ("ireland", "Ireland"), ("dublin", "Ireland"),
                 ("netherlands", "Netherlands"), ("amsterdam", "Netherlands"), ("australia", "Australia"), ("sydney", "Australia"), ("japan", "Japan"), ("tokyo", "Japan")):
        if re.search(r"\b" + re.escape(k.strip(", ")) + r"\b", low) if not k.startswith(",") else low.endswith(k):
            return v
    return ""


def infer_workplace(location: str, title: str, description: str, hint: str = "") -> str:
    h = (hint or "").lower()
    if "remote" in h:
        return "remote"
    if "hybrid" in h:
        return "hybrid"
    if "on" in h and "site" in h or h == "onsite" or "office" in h:
        return "onsite"
    blob = f"{location} {title}".lower()
    if re.search(r"\bhybrid\b", blob):
        return "hybrid"
    if re.search(r"\bremote\b|work from home|\bwfh\b|anywhere", blob):
        return "remote"
    d = (description or "")[:3000].lower()
    if re.search(r"\bhybrid\b", d):
        return "hybrid"
    if re.search(r"fully remote|100% remote|remote[- ]first|work from home|remote position|this is a remote", d):
        return "remote"
    if re.search(r"on-?site|in[- ]office|work from office|\bwfo\b", d):
        return "onsite"
    return "unknown"


def infer_job_type(title: str, hint: str, description: str = "") -> str:
    blob = f"{title} {hint}".lower()
    if re.search(r"\bintern(ship)?\b|\bco-?op\b|summer analyst|\bstipend\b", blob):
        return "internship"
    if re.search(r"graduate trainee|management trainee|\btrainee\b|\bget\b|graduate engineer|apprentice|new grad|campus hire|freshers?\b", blob):
        return "trainee"
    if re.search(r"part[- ]?time", blob):
        return "part_time"
    if re.search(r"contract|contractor|freelance|temporary|\btemp\b|fixed[- ]term", blob):
        return "contract"
    if re.search(r"full[- ]?time|permanent|fulltime|regular", blob):
        return "full_time"
    d = (description or "")[:1500].lower()
    if re.search(r"\binternship\b|\bintern\b", d) and re.search(r"\bduration\b|\bstipend\b|\bmonths?\b", d):
        return "internship"
    return "full_time"


_EXP_PATTERNS = [
    r"(\d{1,2}(?:\.\d)?)\s*(?:\+|plus)?\s*(?:-|–|to)\s*(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)",
    r"(?:minimum|min\.?|at least|atleast|over)\s*(?:of\s*)?(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)",
    r"(\d{1,2}(?:\.\d)?)\s*\+\s*(?:years?|yrs?)",
    r"(\d{1,2}(?:\.\d)?)\s*(?:years?|yrs?)(?:'s)?\s*(?:of\s*)?(?:professional\s+|relevant\s+|industry\s+|hands-on\s+|work\s+|working\s+)?(?:experience|exp\b)",
]


def parse_experience(text: str, title: str = "", hint: str = "") -> tuple[float | None, float | None]:
    blob = f"{hint}\n{title}\n{text or ''}"
    low = blob.lower()
    if re.search(r"\b(fresher|freshers|entry[- ]level|no experience required|0\s*(?:-|to|–)\s*1\s*(?:years?|yrs?)|recent graduate|new grad|graduating|final[- ]year|students?\b.*\b(?:20\d\d|batch))", low) or re.search(r"\bintern(ship)?\b", (title + hint).lower()):
        base = (0.0, 1.0)
    else:
        base = None
    mins = []
    maxes = []
    for sent in re.split(r"(?<=[.!?\n•])", blob):
        s = sent.lower()
        if not re.search(r"experience|exp\b|years? in|yrs", s):
            continue
        if re.search(r"(company|we|our|history|founded|since|over the (?:past|last))\s.*\d+\s*(?:\+\s*)?years", s) and "experience" not in s:
            continue
        for pat in _EXP_PATTERNS:
            for m in re.finditer(pat, s):
                a = float(m.group(1))
                b = float(m.group(2)) if m.lastindex and m.lastindex >= 2 and m.group(2) else None
                if a > 25 or (b is not None and b > 30):
                    continue
                mins.append(a)
                if b is not None:
                    maxes.append(b)
    if mins:
        lo = min(mins)
        hi = max(maxes) if maxes else None
        if base and lo <= 1:
            return 0.0, hi if hi is not None else 1.0
        return lo, hi
    seniority = (title + " " + hint).lower()
    if re.search(r"\b(principal|staff|director|vp|head of|architect)\b", seniority):
        return 8.0, None
    if re.search(r"\b(senior|sr\.?|lead)\b", seniority):
        return 4.0, None
    if re.search(r"\b(mid[- ]?senior|mid[- ]level|associate)\b", seniority) and "associate" not in (title or "").lower():
        return 2.0, None
    return base if base else (None, None)


def parse_salary(text: str) -> tuple[float | None, float | None, str, str]:
    """Return (min, max, currency, period). Understands LPA, ₹/month stipends, $K."""
    t = (text or "").replace(",", "")
    if not t.strip():
        return None, None, "", ""
    low = t.lower()
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|l\.?p\.?a)", low)
    if m:
        return float(m.group(1)) * 1e5, float(m.group(2)) * 1e5, "INR", "year"
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:lpa|lakhs? per annum|l\.?p\.?a)", low)
    if m:
        v = float(m.group(1)) * 1e5
        return v, v, "INR", "year"
    cur = "INR" if ("₹" in t or "inr" in low or "rs" in low) else ("USD" if "$" in t or "usd" in low else ("EUR" if "€" in t or "eur" in low else ("GBP" if "£" in t else "")))
    period = "month" if re.search(r"/\s*month|per month|monthly|/mo\b|p\.m\.", low) else ("hour" if re.search(r"/\s*h(?:ou)?r|per hour|hourly", low) else ("year" if re.search(r"/\s*year|per annum|annual|/yr|p\.a\.|a year", low) else ""))
    nums = [float(x) * (1000 if k.lower() == "k" else 1) for x, k in re.findall(r"(\d+(?:\.\d+)?)\s*(k)?\b", t, re.I)]
    nums = [n for n in nums if n >= 500]
    if not nums:
        if "unpaid" in low:
            return 0.0, 0.0, cur or "INR", "month"
        return None, None, cur, period
    lo, hi = min(nums[:2]), max(nums[:2])
    if not period:
        period = "month" if (cur == "INR" and hi < 200000) else "year"
    return lo, hi, cur, period


def parse_deadline(text: str) -> datetime | None:
    m = re.search(r"(?:apply by|last date(?: to apply)?|deadline|applications? (?:close|closes|closing)(?: on| by)?|apply before|closing date)\s*[:\-–]?\s*([A-Za-z0-9 ,./\-]{6,30})", text or "", re.I)
    if not m:
        return None
    try:
        d = dtparser.parse(m.group(1), fuzzy=True, dayfirst=True)
        if 2020 < d.year < 2100:
            return d.replace(tzinfo=None)
    except Exception:
        return None
    return None


def canonical_job_type_label(jt: str) -> str:
    return {"internship": "Internship", "full_time": "Full-time", "part_time": "Part-time", "contract": "Contract", "trainee": "Graduate trainee"}.get(jt, jt or "")
