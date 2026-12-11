"""Extract structured eligibility/requirements from a job description.

Rules first (free, instant). For the most promising jobs an AI pass refines
the result once per job (shared by all users -> quota friendly)."""
from __future__ import annotations

import logging
import re

from ..discovery.normalize import parse_experience
from ..llm.client import LLMUnavailable, chat_json
from ..parsing.fields import normalize_degree
from ..skills.extract import canonical, extract_skills

log = logging.getLogger("venator.requirements")

PREFERRED_HDR = re.compile(r"(nice to have|good to have|preferred|bonus|plus points?|would be a plus|desirable|it'?s a plus|added advantage|not required but)", re.I)
REQUIRED_HDR = re.compile(r"(requirements?|qualifications?|must have|what you(?:'ll)? need|what we(?:'re)? looking for|you have|skills required|basic qualifications|minimum qualifications|eligibility|who you are|key skills)", re.I)
RESP_HDR = re.compile(r"(responsibilities|what you(?:'ll)? do|role|about the role|the job|your impact|day to day|about us|about the company|benefits|perks|why join)", re.I)

STRICT_CS_RX = re.compile(r"(only|strictly|must be|exclusively)\s+(?:from\s+)?(?:b\.?\s?tech|b\.?e\.?)?\s*\(?\s*(cse|cs|computer science|it|information technology)", re.I)
# "CSE only", "Computer Science Engineering (CSE) students only", "CSE/IT branches only"
_CS = r"(?:\bcse\b|\bcs\b|computer science(?:\s+(?:and|&)\s+engineering|\s+engineering)?|information technology|(?-i:\bIT\b))"
STRICT_POST_RX = re.compile(_CS + r"(?:\s*(?:/|,|&|and|or)\s*" + _CS + r")*\s*(?:\([^)]{0,20}\))?\s*(?:students?|graduates?|candidates?|branch(?:es)?|streams?)?\s*\b(?:only|exclusively)\b(?!\s+(?:if|when|matters|takes|a|the)\b)", re.I)
# "only for CSE", "open only to B.Tech CSE"
STRICT_FOR_RX = re.compile(r"\b(?:only|exclusively)\s+(?:open\s+)?(?:for|to)\s+(?:b\.?\s?tech\s+|b\.?e\.?\s+)?\(?\s*" + _CS, re.I)
# "Other branches are not eligible", "non-CS streams need not apply"
OTHERS_EXCLUDED_RX = re.compile(r"\b(?:other|non[- ]?(?:cs|cse|it|computer science))\s+(?:engineering\s+)?(?:branches|streams|disciplines|departments)\s+(?:are\s+|will\s+)?(?:not\s+(?:be\s+)?(?:eligible|considered|allowed|accepted)|need\s+not\s+apply|ineligible)", re.I)
BRANCH_LIST_RX = re.compile(r"(?:b\.?\s?tech|b\.?\s?e\.?|bachelor'?s?|degree|graduates?)[^.\n]{0,40}?\b(?:in|from|-)\s+((?:cse|cs|it|ece|eee|ee|mech|civil|computer science|information technology|electronics|electrical|mechanical|mca|bca)[^.\n]{0,80})", re.I)
RELATED_RX = re.compile(r"(or (?:a )?related|or equivalent|any (?:branch|stream|discipline)|all branches|relevant (?:field|discipline|stream)|related (?:field|discipline|stream|technical)|similar (?:field|stream)|or other engineering|any engineering)", re.I)
ANY_GRAD_RX = re.compile(r"(any graduate|any degree|graduate in any|any stream|all streams|bachelor'?s degree in any)", re.I)
GRAD_YEAR_RX = re.compile(r"(?:batch(?:es)?|graduat(?:ing|ion|es|ed)|pass(?:ing)?[- ]?outs?|passed out|class of|year of passing|yop|graduating in|eligible batch(?:es)?)[^.\n]{0,40}?((?:20\d\d)(?:\s*(?:,|/|&|and|or|-|–|to)\s*(?:20\d\d))*)", re.I)
GRAD_YEAR_RX2 = re.compile(r"((?:20\d\d)(?:\s*(?:,|/|&|and|or)\s*20\d\d)*)\s*(?:batch|pass[- ]?outs?|graduates|grads)\b", re.I)
CGPA_REQ_RX = re.compile(r"(?:(?:minimum|min\.?|at least|atleast|above|more than|>=?|≥)\s*(?:of\s*)?(?:a\s*)?(?:cgpa|cpi|gpa)?\s*(?:of\s*)?(\d(?:\.\d{1,2})?)\s*(?:/\s*10)?\s*(?:cgpa|cpi|gpa)?|(?:cgpa|cpi|gpa)\s*(?:of\s*)?(?:>=?|≥|above|minimum|min\.?|at least|of at least)?\s*(\d(?:\.\d{1,2})?)\s*(?:\+|and above|or above|or more)?)", re.I)
PCT_REQ_RX = re.compile(r"(?:minimum|min\.?|at least|atleast|above|>=?|≥)?\s*(\d{2})\s*%\s*(?:or above|and above|\+)?\s*(?:marks|aggregate|throughout|in (?:10th|12th|graduation|all))", re.I)
BACKLOG_RX = re.compile(r"(no (?:active |current |standing )?backlogs?|without (?:any )?backlogs?|zero backlogs?|backlogs? (?:are )?not allowed)", re.I)


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Return [(header_kind, chunk)] where header_kind in required/preferred/resp/other."""
    chunks: list[tuple[str, str]] = []
    kind = "other"
    buf: list[str] = []
    for line in (text or "").splitlines():
        s = line.strip()
        short = len(s) <= 80 and not s.startswith("•")
        if short and PREFERRED_HDR.search(s):
            chunks.append((kind, "\n".join(buf)))
            kind, buf = "preferred", []
            continue
        if short and REQUIRED_HDR.search(s) and not PREFERRED_HDR.search(s):
            chunks.append((kind, "\n".join(buf)))
            kind, buf = "required", []
            continue
        if short and RESP_HDR.search(s) and len(s) <= 50:
            chunks.append((kind, "\n".join(buf)))
            kind, buf = "resp", []
            continue
        # inline "nice to have" bullets
        if PREFERRED_HDR.search(s) and s.startswith("•"):
            chunks.append(("preferred", s))
            continue
        buf.append(line)
    chunks.append((kind, "\n".join(buf)))
    return [c for c in chunks if c[1].strip()]


def extract_requirements(title: str, description: str, job_type: str = "", experience_hint: str = "") -> dict:
    text = description or ""
    sections = _split_sections(text)
    req_skills: list[str] = []
    pref_skills: list[str] = []
    other_skills: list[str] = []
    for kind, chunk in sections:
        sk = extract_skills(chunk)
        if kind == "preferred":
            pref_skills += sk
        elif kind in ("required",):
            req_skills += sk
        else:
            other_skills += sk
    title_sk = extract_skills(title)
    if not req_skills:
        req_skills = other_skills
    else:
        pref_skills += [s for s in other_skills if s not in req_skills]
    req = list(dict.fromkeys(title_sk + req_skills))
    pref = [s for s in dict.fromkeys(pref_skills) if s not in req]
    exp_min, exp_max = parse_experience(text, title, experience_hint)

    degrees = sorted({d for d in (normalize_degree(m.group(0)) for m in re.finditer(r"\b(b\.?\s?tech|b\.?\s?e\b\.?|m\.?\s?tech|mca|bca|mba|pgdm|b\.?\s?sc|m\.?\s?sc|bachelor'?s?|master'?s?|ph\.?\s?d|diploma|b\.?\s?com|b\.?\s?a\b\.?|m\.?\s?a\b\.?|bba|m\.?\s?phil)\b[^.\n,;]{0,25}", text, re.I)) if d})
    if re.search(r"\bbachelor'?s?\b", text, re.I) and not degrees:
        degrees = ["Bachelor's"]
    if re.search(r"\bmaster'?s?\b(?! of none)", text, re.I) and "Master's" not in degrees and not any(d in degrees for d in ("M.Tech", "MCA", "MBA", "M.Sc", "M.A.")):
        degrees.append("Master's")

    branches: list[str] = []
    strict_m = STRICT_CS_RX.search(text) or STRICT_POST_RX.search(text) or STRICT_FOR_RX.search(text)
    strict = bool(strict_m) or bool(OTHERS_EXCLUDED_RX.search(text))
    m = BRANCH_LIST_RX.search(text)
    if m:
        blob = m.group(1).lower()
        for name, pat in (("CSE", r"\bcse\b|\bcs\b|computer science|computer engineering"), ("IT", r"\bit\b|information technology"), ("ECE", r"\bece\b|electronics"), ("EEE", r"\beee\b|\bee\b|electrical"), ("Mechanical", r"\bmech"), ("Civil", r"\bcivil\b"), ("MCA", r"\bmca\b"), ("BCA", r"\bbca\b")):
            if re.search(pat, blob):
                branches.append(name)
        if RELATED_RX.search(m.group(0) + text[m.end():m.end() + 60]):
            strict = False
    if strict and not branches and strict_m:
        # read on to the end of the clause: "only CSE and IT students", "open only to CSE/IT/ECE"
        blob = re.split(r"[;\n]|(?<!\bB)(?<!\bE)\.(?=\s|$)", text[strict_m.start():strict_m.end() + 60])[0]
        for name, pat in (("CSE", r"\bcse\b|\bcs\b|computer science|computer engineering"), ("IT", r"(?-i:\bIT\b)|information technology"),
                          ("ECE", r"\bece\b|electronics"), ("EEE", r"\beee\b|electrical")):
            if re.search(pat, blob, re.I):
                branches.append(name)
    related = bool(RELATED_RX.search(text)) or bool(ANY_GRAD_RX.search(text))
    branch_strict = strict and bool(branches) and not related

    years: set[int] = set()
    for rx in (GRAD_YEAR_RX, GRAD_YEAR_RX2):
        for mm in rx.finditer(text):
            span = mm.group(1)
            ys = [int(y) for y in re.findall(r"20\d\d", span)]
            if re.search(r"\d\s*(?:-|–|to)\s*20", span) and len(ys) == 2 and ys[1] - ys[0] <= 4:
                ys = list(range(ys[0], ys[1] + 1))
            years.update(y for y in ys if 2015 <= y <= 2035)

    cgpa_min = None
    for mm in CGPA_REQ_RX.finditer(text):
        val = mm.group(1) or mm.group(2)
        if val:
            v = float(val)
            ctx = text[max(0, mm.start() - 30):mm.end() + 10].lower()
            if 5.0 <= v <= 10 and ("cgpa" in ctx or "gpa" in ctx or "cpi" in ctx or "/10" in ctx):
                cgpa_min = v if cgpa_min is None else min(cgpa_min, v)
    pct_min = None
    for mm in PCT_REQ_RX.finditer(text):
        v = float(mm.group(1))
        if 40 <= v <= 95:
            pct_min = v if pct_min is None else min(pct_min, v)
    backlogs_allowed = None if not BACKLOG_RX.search(text) else False

    return {
        "required_skills": req[:30],
        "preferred_skills": pref[:20],
        "experience_min": exp_min,
        "experience_max": exp_max,
        "degrees": degrees,
        "branches": branches,
        "branch_strict": branch_strict,
        "any_graduate": bool(ANY_GRAD_RX.search(text)),
        "grad_years": sorted(years),
        "cgpa_min": cgpa_min,
        "percentage_min": pct_min,
        "backlogs_allowed": backlogs_allowed,
        "keywords": _keywords(title, text),
        "method": "rules",
    }


_STOP = set("""a an the and or of to in for with on at by from as is are be will you your we our us this that it its
their they them can may must should would could have has had not no yes all any more most other such than then there
these those who whom which what when where why how about into over under within across per via etc including include
work working role team teams job position company candidates candidate experience years year strong good great
ability skills skill knowledge understanding excellent using use used new well also including help build""".split())


def _keywords(title: str, text: str, n: int = 25) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z+#.\-]{2,}", f"{title} {title} {text}")
    freq: dict[str, int] = {}
    for w in words:
        lw = w.lower().strip(".-")
        if lw in _STOP or len(lw) < 3:
            continue
        freq[lw] = freq.get(lw, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: -kv[1])[:n]]


AI_PROMPT = """You extract hiring requirements from a job posting. Answer ONLY with JSON:
{"required_skills":[...], "preferred_skills":[...], "experience_min_years": number|null, "experience_max_years": number|null,
 "degrees":[...], "branches":[...], "branch_strict": bool, "grad_years":[int...], "cgpa_min": number|null,
 "percentage_min": number|null, "backlogs_allowed": bool|null, "job_type": "internship|full_time|part_time|contract|trainee|null",
 "deadline": "YYYY-MM-DD"|null, "eligibility_notes": "one short sentence"}
Rules: only include what the posting states; skills are short canonical names (e.g. "Spring Boot", "PostgreSQL");
branch_strict is true ONLY if the posting explicitly restricts to specific branches with no "or related/equivalent" wording;
experience is the professional experience required (0 for freshers/interns)."""


def ai_requirements(title: str, company: str, description: str) -> dict | None:
    try:
        data = chat_json(
            [{"role": "system", "content": AI_PROMPT}, {"role": "user", "content": f"Title: {title}\nCompany: {company}\n\n{description[:9000]}"}],
            purpose="jd_requirements", max_tokens=900,
        )
    except (LLMUnavailable, ValueError) as e:
        log.info("AI requirements skipped: %s", e)
        return None
    if not isinstance(data, dict):
        return None
    out = {
        "required_skills": [canonical(s) for s in data.get("required_skills") or [] if isinstance(s, str)][:30],
        "preferred_skills": [canonical(s) for s in data.get("preferred_skills") or [] if isinstance(s, str)][:20],
        "experience_min": data.get("experience_min_years"),
        "experience_max": data.get("experience_max_years"),
        "degrees": [normalize_degree(d) or d for d in data.get("degrees") or [] if isinstance(d, str)],
        "branches": [b for b in data.get("branches") or [] if isinstance(b, str)],
        "branch_strict": bool(data.get("branch_strict")),
        "grad_years": [int(y) for y in data.get("grad_years") or [] if str(y).isdigit()],
        "cgpa_min": data.get("cgpa_min"),
        "percentage_min": data.get("percentage_min"),
        "backlogs_allowed": data.get("backlogs_allowed"),
        "eligibility_notes": (data.get("eligibility_notes") or "")[:300],
        "ai_job_type": data.get("job_type"),
        "ai_deadline": data.get("deadline"),
        "method": "llm",
    }
    return out


def merge_requirements(rules: dict, ai: dict | None) -> dict:
    if not ai:
        return rules
    merged = dict(rules)
    for k, v in ai.items():
        if v in (None, [], ""):
            continue
        if k in ("required_skills", "preferred_skills"):
            merged[k] = list(dict.fromkeys(v + [s for s in rules.get(k, []) if s not in v]))
        else:
            merged[k] = v
    # rule-detected "related branches" wording always keeps branch matching liberal
    if not rules.get("branch_strict"):
        merged["branch_strict"] = bool(ai.get("branch_strict")) and rules.get("branch_strict", False)
    merged["method"] = "llm"
    return merged
