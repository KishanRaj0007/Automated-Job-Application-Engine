"""Heuristic resume parser (PDF/DOCX/TXT -> career-bank items).

Works without any AI. When an AI provider is configured, `ai_structure()` in
`app.services.parsing.ai_parse` refines the result, but every AI-proposed
bullet is checked against the source text so nothing can be invented.
"""
from __future__ import annotations

import re

from ..resume.template import SECTION_ACCEPTS, _assign_fields, classify_section
from ..skills.extract import extract_skills, split_skill_list
from .extract import BULLET_RX, Extracted, Line
from .fields import (
    EMAIL_RX,
    PHONE_RX,
    extract_branch,
    extract_cgpa,
    extract_percentage,
    normalize_degree,
    split_date_range,
)

HEADING_RX = re.compile(
    r"^(?:professional\s+|work\s+|technical\s+|relevant\s+|academic\s+|key\s+|core\s+|personal\s+)?"
    r"(summary|objective|profile|about me|education|academics?|academic details|qualifications?|experience|work experience|"
    r"employment(?: history)?|internships?|projects?|personal projects|academic projects|skills|technical skills|"
    r"skills (?:&|and) (?:tools|interests)|core competencies|competencies|certifications?|certificates|courses|licenses|"
    r"achievements|awards|honou?rs|honou?rs (?:&|and) awards|accomplishments|publications|research|"
    r"leadership|positions? of responsibility|extra[- ]?curricular(?: activities)?|activities|volunteer(?:ing| experience)?|"
    r"coursework|relevant coursework|languages|interests|hobbies|trainings?|workshops|scholastic achievements|"
    r"clinical experience|field work|practicum|research experience)\s*:?$",
    re.I,
)


def _is_heading(ln: Line, median_size: float) -> bool:
    t = ln.left.strip().strip(":").strip()
    if not t or len(t) > 45 or ln.bullet or ln.right:
        return False
    if HEADING_RX.match(t):
        return True
    words = t.split()
    return len(words) <= 4 and t.isupper() and len(t) > 3 and not EMAIL_RX.search(t) and (ln.size >= median_size or ln.bold)


def _contact(ex: Extracted) -> dict:
    text = ex.text
    out: dict[str, str] = {}
    em = EMAIL_RX.search(text)
    if em:
        out["email"] = em.group(0).strip(".")
    for m in PHONE_RX.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 10 <= len(digits) <= 13:
            out["phone"] = m.group(0).strip()
            break
    urls = list(ex.links) + re.findall(r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in/[\w\-%]+|github\.com/[\w\-]+|[\w\-]+\.(?:github\.io|vercel\.app|netlify\.app|dev|me)(?:/\S*)?)", text, re.I)
    for u in urls:
        low = u.lower()
        full = u if low.startswith("http") else "https://" + u
        if "linkedin.com/in" in low and "linkedin" not in out:
            out["linkedin"] = full.rstrip("/.,")
        elif "github.com/" in low and "github" not in out and low.count("/") <= 4:
            out["github"] = re.sub(r"(github\.com/[\w\-]+).*", r"\1", full)
        elif not low.startswith("mailto") and "portfolio" not in out and ("github.io" in low or "vercel.app" in low or "netlify.app" in low or low.endswith((".dev", ".me"))):
            out["portfolio"] = full
    # name: biggest text in first lines (pdf) or first line
    head = [l for l in ex.lines[:8] if l.text and not EMAIL_RX.search(l.text) and not _is_heading(l, 0)]
    if head:
        cand = max(head[:4], key=lambda l: l.size) if any(l.size for l in head) else head[0]
        name = re.sub(r"[|•].*$", "", cand.left).strip()
        if 2 <= len(name.split()) <= 5 and not re.search(r"\d|@|resume|curriculum", name, re.I):
            out["full_name"] = name.title() if name.isupper() else name
    loc = re.search(r"\b(Bengaluru|Bangalore|Mumbai|Pune|Hyderabad|Chennai|Delhi|New Delhi|Noida|Gurugram|Gurgaon|Kolkata|Ahmedabad|Jaipur|Chandigarh|Indore|Kochi|Lucknow|Bhopal|Nagpur)\b(?:,\s*[A-Z][a-z]+)?", " ".join(l.text for l in ex.lines[:6]))
    if loc:
        out["location"] = loc.group(0)
    return out


def _sections(ex: Extracted) -> list[tuple[str, list[Line]]]:
    sizes = sorted(l.size for l in ex.lines if l.size) or [0]
    median = sizes[len(sizes) // 2]
    secs: list[tuple[str, list[Line]]] = [("__header__", [])]
    for ln in ex.lines:
        if _is_heading(ln, median):
            secs.append((ln.left.strip().strip(":").strip(), []))
        else:
            secs[-1][1].append(ln)
    return secs


def _strip_bullet(t: str) -> str:
    return BULLET_RX.sub("", t, count=1).strip()


def _entries(lines: list[Line]) -> list[dict]:
    """Group lines into entries: header lines followed by bullets."""
    entries: list[dict] = []
    cur: dict | None = None
    last_was_bullet = False
    base_x = min((l.x0 for l in lines if not l.bullet), default=0)
    for ln in lines:
        if ln.bullet:
            if cur is None:
                cur = {"headers": [], "bullets": []}
                entries.append(cur)
            cur["bullets"].append(_strip_bullet(ln.left) + ((" " + ln.right) if ln.right else ""))
            last_was_bullet = True
            continue
        # continuation of a wrapped bullet: indented and not bold, no right column
        if last_was_bullet and cur and cur["bullets"] and not ln.bold and not ln.right and (ln.x0 > base_x + 4 or ln.left[:1].islower()):
            cur["bullets"][-1] += " " + ln.left
            continue
        is_new_header = (cur is None) or last_was_bullet or (ln.bold and cur["headers"] and not cur["bullets"] and len(cur["headers"]) >= 2)
        if is_new_header:
            cur = {"headers": [], "bullets": []}
            entries.append(cur)
        cur["headers"].append(ln)
        last_was_bullet = False
    return entries


def _entry_to_item(kind_section: str, e: dict) -> dict | None:
    slots = []
    for hl in e["headers"]:
        for part, side in ((hl.left, "left"), (hl.right, "right")):
            for chunk in re.split(r"\s+\|\s+|\s{2,}", part or ""):
                chunk = chunk.strip(" ,|")
                if chunk:
                    slots.append({"text": chunk, "wrapper": "textbf" if hl.bold else ("emph" if hl.italic else "plain")})
    if not slots and not e["bullets"]:
        return None
    fields = _assign_fields(kind_section, slots)
    vals: dict[str, str] = {}
    extra = []
    for s, f in zip(slots, fields):
        if f.startswith("extra") or f.startswith("skip"):
            extra.append(s["text"])
        elif f not in vals:
            vals[f] = s["text"]
    accepts = SECTION_ACCEPTS.get(kind_section, ["other"])
    kind = accepts[0]
    if kind_section in ("experience",) and re.search(r"\bintern", vals.get("title", "") + " " + vals.get("organization", ""), re.I):
        kind = "internship"
    start, end = split_date_range(vals.get("dates_text", ""))
    tech = split_skill_list(vals.get("tech", "")) if vals.get("tech") else []
    item = {
        "kind": kind,
        "title": vals.get("title", "") or (extra.pop(0) if extra else ""),
        "organization": vals.get("organization", ""),
        "location": vals.get("location", ""),
        "dates_text": vals.get("dates_text", ""),
        "start_date": start,
        "end_date": end,
        "url": vals.get("url", ""),
        "tech": tech,
        "details": {},
        "bullets": [{"text": b} for b in e["bullets"] if b.strip()],
    }
    if extra:
        item["details"]["extra"] = extra
    if kind == "education":
        blob = " ".join(s["text"] for s in slots)
        cg, scale = extract_cgpa(blob + " " + " ".join(e["bullets"]))
        if cg:
            item["details"]["cgpa"] = cg
            item["details"]["cgpa_scale"] = scale
        else:
            pct = extract_percentage(blob)
            if pct:
                item["details"]["percentage"] = pct
        item["details"]["degree"] = normalize_degree(item["title"] or blob)
        item["details"]["branch"] = extract_branch(item["title"])
        if end and re.match(r"\d{4}", end):
            item["details"]["grad_year"] = int(end[:4])
        elif start and re.match(r"\d{4}", start) and not end:
            item["details"]["grad_year"] = int(start[:4])
    return item


def parse_resume(ex: Extracted) -> dict:
    """Return {profile, items, skills, summary, warnings}."""
    result: dict = {"profile": _contact(ex), "items": [], "skills": [], "warnings": []}
    order = 0
    for title, lines in _sections(ex):
        if title == "__header__":
            continue
        kind = classify_section(title)
        if kind == "summary":
            result["profile"]["summary"] = " ".join(l.text for l in lines)[:2000]
            continue
        if kind == "skills" or re.search(r"language|interest|hobb", title, re.I):
            if re.search(r"interest|hobb", title, re.I):
                result["profile"].setdefault("interests", " ".join(l.text for l in lines)[:500])
                continue
            for ln in lines:
                t = _strip_bullet(ln.text).replace("  |  ", " ")
                m = re.match(r"^([A-Za-z &/\-]{2,40})\s*[:\-–]\s*(.+)$", t)
                group, rest = (m.group(1).strip(), m.group(2)) if m else ("", t)
                if re.search(r"language", title, re.I) and not group:
                    group = "Languages Known"
                for s in split_skill_list(rest):
                    if 1 <= len(s) <= 60:
                        result["skills"].append({"name": s, "group": group})
            continue
        if kind in ("achievements", "certifications", "coursework") or (kind in ("leadership", "other") and all(l.bullet for l in lines[:3]) and lines):
            for ln in lines:
                t = _strip_bullet(ln.text).replace("  |  ", " — ")
                if not t or len(t) < 3:
                    continue
                if not ln.bullet and result["items"] and result["items"][-1].get("_section") == title and ln.left[:1].islower():
                    result["items"][-1]["title"] += " " + t
                    continue
                item_kind = SECTION_ACCEPTS.get(kind, ["other"])[0]
                if kind == "coursework":
                    for c in split_skill_list(t):
                        result["items"].append({"kind": "coursework", "title": c, "section": title, "_section": title, "sort_order": order, "bullets": [], "details": {}})
                        order += 1
                    continue
                it = {"kind": item_kind, "title": t, "section": title, "_section": title, "sort_order": order, "bullets": [], "details": {}}
                dm = re.search(r"(?:19|20)\d{2}", t)
                if dm:
                    it["dates_text"] = dm.group(0)
                result["items"].append(it)
                order += 1
            continue
        for e in _entries(lines):
            it = _entry_to_item(kind, e)
            if it and (it["title"] or it["organization"] or it["bullets"]):
                it["section"] = title
                it["sort_order"] = order
                order += 1
                if it["kind"] == "project" and not it["tech"]:
                    it["tech"] = extract_skills(" ".join(b["text"] for b in it["bullets"]))[:8]
                result["items"].append(it)
    for it in result["items"]:
        it.pop("_section", None)
    # skills mentioned anywhere (projects/experience) become suggestions
    mentioned = extract_skills(ex.text)
    have = {s["name"].lower() for s in result["skills"]}
    result["mentioned_skills"] = [s for s in mentioned if s.lower() not in have]
    if not result["items"]:
        result["warnings"].append("No sections were recognised – please review and add entries manually.")
    return result


# ---------------------------------------------------------------------------
# Other document types
# ---------------------------------------------------------------------------
CERT_ISSUERS = [
    "Coursera", "Udemy", "edX", "NPTEL", "Swayam", "Google", "Microsoft", "AWS", "Amazon Web Services", "Oracle",
    "IBM", "Cisco", "Meta", "LinkedIn Learning", "HackerRank", "Infosys Springboard", "Great Learning", "Simplilearn",
    "Udacity", "freeCodeCamp", "Salesforce", "Red Hat", "Linux Foundation", "CNCF", "Postman", "MongoDB", "Scaler",
    "Internshala", "SHRM", "CIPD", "NIMHANS", "APA", "Harvard", "Stanford", "Duke", "University of Michigan",
]


def parse_certificate(text: str, filename: str = "") -> dict:
    t = re.sub(r"\s+", " ", text or "").strip()
    issuer = next((i for i in CERT_ISSUERS if re.search(r"\b" + re.escape(i) + r"\b", t, re.I)), "")
    title = ""
    for pat in [
        r"(?:successfully completed|completion of|completed the course|has completed|for completing)\s+(?:the\s+)?(?:course\s+)?[\"“]?([A-Z][^.\n\"”]{3,120}?)[\"”]?(?:\s+(?:on|offered|an online|with|authorized|from|course)\b|[.,]|$)",
        r"(?:certificate of (?:completion|achievement|participation|excellence) (?:in|for))\s+([A-Z][^.\n]{3,100})",
        r"(?:certified|certification)\s*[:\-]?\s*([A-Z][A-Za-z0-9 &+\-]{3,80})",
    ]:
        m = re.search(pat, t)
        if m:
            title = m.group(1).strip(" -–:")
            break
    if not title:
        title = re.sub(r"[_\-]+", " ", filename.rsplit(".", 1)[0]).strip().title()
    date_m = re.search(r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+(?:19|20)\d{2}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(?:19|20)\d{2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(?:19|20)\d{2}|\d{2}[/-]\d{2}[/-](?:19|20)\d{2})", t, re.I)
    cred = re.search(r"(?:credential|certificate|verification)\s*(?:id|no\.?|number|code)\s*[:#]?\s*([A-Z0-9\-]{5,40})", t, re.I)
    url = re.search(r"https?://\S+", t)
    return {
        "kind": "certification",
        "title": title[:200],
        "organization": issuer,
        "dates_text": date_m.group(1) if date_m else "",
        "url": url.group(0).rstrip(".,") if url else "",
        "details": {"credential_id": cred.group(1) if cred else ""},
        "tech": extract_skills(t)[:8],
        "bullets": [],
    }


def parse_transcript(text: str) -> dict:
    t = text or ""
    cg, scale = extract_cgpa(t)
    cgs = re.findall(r"(?:cgpa|cpi|cumulative)[^0-9\n]{0,25}(\d{1,2}\.\d{1,3})", t, re.I)
    if cgs:
        cg = float(cgs[-1])  # the last cumulative value is the latest
        scale = 10.0 if cg > 4.5 else 4.0
    sgpas = [float(x) for x in re.findall(r"(?:sgpa|spi|gpa)[^0-9\n]{0,15}(\d{1,2}\.\d{1,3})", t, re.I)]
    backlog = None
    bm = re.search(r"(?:active\s+)?backlogs?\s*[:\-]?\s*(\d+|nil|none|no)", t, re.I)
    if bm:
        v = bm.group(1).lower()
        backlog = 0 if v in ("nil", "none", "no") else int(v)
    courses = []
    for ln in t.splitlines():
        m = re.match(r"^\s*([A-Z]{2,5}\s?-?\d{3,4}[A-Z]?)\s+(.{4,80}?)\s+(?:\d(?:\.\d)?\s+)?(O|A\+|A|B\+|B|C|D|E|F|S|AA|AB|BB|BC|CC|CD|DD|P|EX|\d{1,3})\s*$", ln)
        if m:
            courses.append({"code": m.group(1), "name": re.sub(r"\s+\d+(\.\d+)?$", "", m.group(2)).strip(), "grade": m.group(3)})
    degree = normalize_degree(t)
    return {
        "cgpa": cg, "cgpa_scale": scale, "sgpa": sgpas[:12], "active_backlogs": backlog,
        "courses": courses[:80], "degree": degree, "branch": extract_branch(t[:3000]),
        "skills": extract_skills(" ".join(c["name"] for c in courses)),
    }


def parse_generic(text: str, kind: str, filename: str = "") -> dict:
    """Project / internship / other supporting documents -> a suggested item."""
    t = text or ""
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    title = lines[0][:150] if lines else filename
    bullets = [_strip_bullet(l) for l in lines[1:] if BULLET_RX.match(l)][:8]
    if not bullets:
        sentences = re.split(r"(?<=[.!?])\s+", " ".join(lines[1:]))
        bullets = [s.strip() for s in sentences if 40 <= len(s.strip()) <= 220][:5]
    item_kind = {"project": "project", "internship": "internship"}.get(kind, "other")
    start, end = split_date_range(t[:600])
    org = ""
    m = re.search(r"(?:at|with|from)\s+([A-Z][\w&.,\- ]{2,60}?)(?:\s+(?:from|for|during|as)\b|[.,\n])", t)
    if m and item_kind == "internship":
        org = m.group(1).strip()
    return {
        "kind": item_kind,
        "title": title,
        "organization": org,
        "start_date": start,
        "end_date": end,
        "tech": extract_skills(t)[:12],
        "bullets": [{"text": b} for b in bullets],
        "details": {},
    }
