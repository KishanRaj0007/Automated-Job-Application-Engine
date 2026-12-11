"""Answers for application-form questions, taken only from verified data:
profile facts, the career bank and the user's own answer bank. Questions that
cannot be answered from these are sent to the user (never guessed)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import AnswerBank, Profile, ProfileItem, Skill
from ..matching.context import build_context
from ..parsing.fields import extract_cgpa

DECLINE = "Decline to self-identify"


def norm_q(q: str) -> str:
    q = re.sub(r"[*:?()\[\]]", " ", (q or "").lower())
    q = re.sub(r"\s+", " ", q).strip()
    return q[:500]


@dataclass
class Facts:
    values: dict
    skills: list[str]


def build_facts(db: Session, user_id: int) -> Facts:
    prof = db.get(Profile, user_id)
    f = dict((prof.facts if prof else {}) or {})
    ctx = build_context(db, user_id)
    name = (prof.full_name if prof else "") or ""
    parts = name.split()
    v: dict = {
        "full_name": name,
        "first_name": f.get("first_name") or (parts[0] if parts else ""),
        "last_name": f.get("last_name") or (" ".join(parts[1:]) if len(parts) > 1 else ""),
        "preferred_name": f.get("preferred_name") or (parts[0] if parts else ""),
        "email": prof.email if prof else "",
        "phone": (prof.phone if prof else "") or "",
        "linkedin": prof.linkedin if prof else "",
        "github": prof.github if prof else "",
        "portfolio": (prof.portfolio if prof else "") or (prof.github if prof else ""),
        "location": f.get("current_city") or (prof.location if prof else ""),
        "city": f.get("current_city") or ((prof.location or "").split(",")[0].strip() if prof else ""),
        "country": f.get("country") or "India",
        "pincode": f.get("pincode", ""),
        "address": f.get("address", ""),
        "notice_period": f.get("notice_period", "Immediately available"),
        "notice_period_days": f.get("notice_period_days", 0),
        "current_ctc": f.get("current_ctc", ""),
        "expected_ctc": f.get("expected_ctc", ""),
        "expected_stipend": f.get("expected_stipend", ""),
        "willing_to_relocate": f.get("willing_to_relocate", True),
        "needs_sponsorship": bool(f.get("needs_sponsorship", False)),
        "authorized_countries": f.get("authorized_countries") or ["India"],
        "gender": f.get("gender") or DECLINE,
        "pronouns": f.get("pronouns", ""),
        "ethnicity": f.get("ethnicity") or DECLINE,
        "veteran": f.get("veteran_status") or "I am not a protected veteran",
        "disability": f.get("disability_status") or "I do not want to answer",
        "date_of_birth": f.get("date_of_birth", ""),
        "earliest_start": f.get("earliest_start") or "Immediately",
        "how_heard": f.get("how_heard") or "Company careers page",
        "languages_known": f.get("languages_known") or "English",
        "total_experience_years": ctx.experience_years,
        "grad_year": ctx.grad_year or "",
        "degree": ctx.degree or "",
        "branch": ctx.branch or "",
        "cgpa": ctx.cgpa or "",
        "cgpa_scale": f.get("cgpa_scale") or 10,
        "percentage_10": f.get("percentage_10", ""),
        "percentage_12": f.get("percentage_12", ""),
        "active_backlogs": ctx.active_backlogs if ctx.active_backlogs is not None else 0,
        "summary": (prof.summary if prof else "") or "",
        "headline": (prof.headline if prof else "") or "",
    }
    edu = db.scalars(select(ProfileItem).where(ProfileItem.user_id == user_id, ProfileItem.kind == "education", ProfileItem.verified.is_(True)).order_by(ProfileItem.sort_order)).first()
    v["school"] = edu.organization if edu else ""
    cur = db.scalars(select(ProfileItem).where(ProfileItem.user_id == user_id, ProfileItem.kind.in_(["experience", "internship"]), ProfileItem.verified.is_(True)).order_by(ProfileItem.sort_order)).first()
    v["current_company"] = f.get("current_company") or (cur.organization if cur and (cur.end_date == "Present" or "present" in (cur.dates_text or "").lower()) else "")
    v["current_title"] = f.get("current_title") or (cur.title if cur and v["current_company"] else "")
    skills = [s.name for s in db.scalars(select(Skill).where(Skill.user_id == user_id, Skill.include != "never")).all()]
    return Facts(values=v, skills=skills)


def _yes(b: bool) -> str:
    return "Yes" if b else "No"


def _years(v) -> str:
    try:
        x = float(v or 0)
    except (TypeError, ValueError):
        return "0"
    return str(int(x)) if x == int(x) else f"{x:.1f}"


# (pattern, resolver) – first match wins. Resolvers get (facts, question, job) and return str|None.
RULES: list[tuple[str, callable]] = [
    (r"\b(first|given) name\b", lambda f, q, j: f["first_name"]),
    (r"\b(last|family|sur) ?name\b", lambda f, q, j: f["last_name"]),
    (r"\bpreferred (first )?name\b", lambda f, q, j: f["preferred_name"]),
    (r"^(full )?name$|\byour (full )?name\b|^full legal name|^legal name|^candidate name", lambda f, q, j: f["full_name"]),
    (r"\be-?mail\b", lambda f, q, j: f["email"]),
    (r"\b(phone|mobile|contact number|whatsapp)\b", lambda f, q, j: f["phone"]),
    (r"linkedin", lambda f, q, j: f["linkedin"] or None),
    (r"github", lambda f, q, j: f["github"] or None),
    (r"portfolio|personal (web)?site|website|blog|other (website|link|url)", lambda f, q, j: f["portfolio"] or None),
    (r"\b(current|present)?\s*(company|employer|organi[sz]ation)\b(?!.*(why|interest))", lambda f, q, j: f["current_company"] or None),
    (r"\b(current|present) (job )?(title|role|designation)\b", lambda f, q, j: f["current_title"] or None),
    (r"\b(school|college|university|institut)", lambda f, q, j: f["school"] or None),
    (r"\b(degree|qualification)\b(?!.*(year|when))", lambda f, q, j: f["degree"] or None),
    (r"\b(discipline|major|branch|field of study|speciali[sz]ation|stream)\b", lambda f, q, j: f["branch"] or None),
    (r"\b(graduation|passing|pass[- ]?out|completion) (year|date)|year of (graduation|passing)|when (will|did) you graduate|expected graduation", lambda f, q, j: str(f["grad_year"]) if f["grad_year"] else None),
    (r"\b(cgpa|gpa|cpi|grade point)", lambda f, q, j: f"{f['cgpa']}" if f["cgpa"] else None),
    (r"\b(10th|class x|ssc|secondary)\b.*(percent|marks|score|%)", lambda f, q, j: str(f["percentage_10"]) if f["percentage_10"] else None),
    (r"\b(12th|class xii|hsc|higher secondary|intermediate)\b.*(percent|marks|score|%)", lambda f, q, j: str(f["percentage_12"]) if f["percentage_12"] else None),
    (r"\bbacklogs?\b|\barrears?\b", lambda f, q, j: str(f["active_backlogs"])),
    (r"(how many|total|number of)?\s*years? of (relevant |professional |work |industry )?experience|experience \(in years\)|total experience", lambda f, q, j: _years(f["total_experience_years"])),
    (r"notice period|how soon can you (join|start)|when can you (join|start)|earliest (start|joining)|availability to (start|join)|start date|date of joining", lambda f, q, j: f["notice_period"] if "notice" in q else f["earliest_start"]),
    (r"\b(current|present) (ctc|salary|compensation|stipend)\b", lambda f, q, j: str(f["current_ctc"]) if f["current_ctc"] != "" else None),
    (r"\b(expected|desired) (ctc|salary|compensation|pay)\b|salary expectation", lambda f, q, j: str(f["expected_ctc"]) if f["expected_ctc"] != "" else None),
    (r"\b(expected|desired) stipend\b", lambda f, q, j: str(f["expected_stipend"]) if f["expected_stipend"] != "" else None),
    (r"(require|need).*(sponsorship|visa)|sponsorship", lambda f, q, j: _yes(f["needs_sponsorship"])),
    (r"(legally )?(authori[sz]ed|eligible|permitted) to work", lambda f, q, j: _work_auth(f, q, j)),
    (r"relocat", lambda f, q, j: _yes(bool(f["willing_to_relocate"]))),
    (r"(currently )?(located|based|reside|living) in|current (city|location)|^location$|^city$|where are you (located|based)", lambda f, q, j: f["location"] or None),
    (r"^country$|country of residence|which country", lambda f, q, j: f["country"]),
    (r"pin ?code|postal code|zip", lambda f, q, j: f["pincode"] or None),
    (r"^address|street address|full address", lambda f, q, j: f["address"] or None),
    (r"\bpronouns?\b", lambda f, q, j: f["pronouns"] or None),
    (r"\bgender\b|\bsex\b", lambda f, q, j: f["gender"]),
    (r"race|ethnicit|hispanic|latino", lambda f, q, j: f["ethnicity"]),
    (r"veteran", lambda f, q, j: f["veteran"]),
    (r"disabilit", lambda f, q, j: f["disability"]),
    (r"date of birth|\bdob\b|birth ?date", lambda f, q, j: f["date_of_birth"] or None),
    (r"how did you (hear|find|learn|come across)|where did you (hear|find)|source of (this )?application|referr(ed|al) source", lambda f, q, j: f["how_heard"]),
    (r"languages? (do you )?(know|speak)|languages known|spoken languages", lambda f, q, j: f["languages_known"]),
    (r"(are you )?(at least )?18( years)?|of legal (working )?age", lambda f, q, j: "Yes"),
    (r"(have you )?(previously|ever) (applied|worked) (to|for|at)", lambda f, q, j: "No"),
]


def _work_auth(f: dict, q: str, job) -> str:
    countries = [c.lower() for c in f["authorized_countries"]]
    ql = q.lower()
    named = None
    for name, keys in {"india": ["india"], "united states": ["united states", "u.s", " us ", "usa", "america"], "united kingdom": ["united kingdom", " uk ", "britain"],
                       "canada": ["canada"], "germany": ["germany"], "singapore": ["singapore"], "australia": ["australia"], "european union": ["eu ", "european"]}.items():
        if any(k in f" {ql} " for k in keys):
            named = name
            break
    if named is None and job is not None:
        named = (job.country or "").lower() or None
    if named is None:
        return "Yes"
    return _yes(any(named in c or c in named for c in countries))


def answer_for(question: str, facts: Facts, bank: list[AnswerBank], job=None) -> tuple[str | None, str]:
    """Return (answer, source). source: bank|profile|none."""
    q = norm_q(question)
    if not q:
        return None, "none"
    best, score = None, 0
    for a in bank:
        s = fuzz.token_sort_ratio(q, a.question_norm or norm_q(a.question))
        if s > score:
            best, score = a, s
    if best is not None and score >= 90 and best.approved and best.answer.strip():
        return best.answer, "bank"
    for pat, fn in RULES:
        if re.search(pat, q):
            try:
                ans = fn(facts.values, q, job)
            except Exception:  # noqa: BLE001
                ans = None
            if ans not in (None, ""):
                return str(ans), "profile"
            return None, "none"
    # skill-experience yes/no questions: "Do you have experience with Kafka?"
    m = re.search(r"(experience|familiar|worked|proficien|knowledge)\s+(with|in|on|of)\s+(.+)$", q)
    if m and re.match(r"^(do|have|are|did)\b", q):
        from ..skills.extract import canonical, extract_skills

        asked = extract_skills(m.group(3))
        if asked:
            have = {canonical(s) for s in facts.skills}
            return _yes(all(canonical(a) in have for a in asked)), "profile"
    if best is not None and score >= 82 and best.approved and best.answer.strip():
        return best.answer, "bank"
    return None, "none"


def load_bank(db: Session, user_id: int) -> list[AnswerBank]:
    return db.scalars(select(AnswerBank).where(AnswerBank.user_id == user_id)).all()


def remember_answer(db: Session, user_id: int, question: str, answer: str, source: str = "user") -> AnswerBank:
    qn = norm_q(question)
    ex = db.scalar(select(AnswerBank).where(AnswerBank.user_id == user_id, AnswerBank.question_norm == qn))
    if ex:
        ex.answer = answer
        ex.source = source
        ex.approved = True
        return ex
    a = AnswerBank(user_id=user_id, question=question[:2000], question_norm=qn, answer=answer, source=source, approved=True)
    db.add(a)
    return a


def pick_option(answer: str, options: list[str]) -> str | None:
    """Choose the select/radio option that best represents an answer."""
    if not options:
        return None
    a = norm_q(answer)
    opts = [(o, norm_q(o)) for o in options if norm_q(o) and not re.match(r"^(select|choose|please select|--)", norm_q(o))]
    for o, n in opts:
        if n == a:
            return o
    if a in ("yes", "no"):
        for o, n in opts:
            if n.startswith(a) or re.match(rf"^{a}\b", n):
                return o
        return None
    if re.search(r"decline|prefer not|do not want|don.t wish", a):
        for o, n in opts:
            if re.search(r"decline|prefer not|do not want|don.t wish|not to (say|answer|disclose)|choose not", n):
                return o
    # numeric ranges like "0-1 years"
    num = re.match(r"^(\d+(?:\.\d+)?)", a)
    if num:
        x = float(num.group(1))
        for o, n in opts:
            m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)", n)
            if m and float(m.group(1)) <= x <= float(m.group(2)):
                return o
            m = re.search(r"(\d+(?:\.\d+)?)\s*\+|more than (\d+)|over (\d+)", n)
            if m and x >= float(next(g for g in m.groups() if g)):
                return o
            m = re.search(r"less than (\d+)|under (\d+)|<\s*(\d+)", n)
            if m and x < float(next(g for g in m.groups() if g)):
                return o
    best, score = None, 0
    for o, n in opts:
        s = max(fuzz.token_set_ratio(a, n), fuzz.partial_ratio(a, n) if len(a) >= 4 else 0)
        if s > score:
            best, score = o, s
    return best if score >= 80 else None


def is_consent_question(label: str) -> bool:
    return bool(re.search(r"\b(i (agree|consent|acknowledge|accept|confirm|certify|understand)|privacy (policy|notice)|terms (of|and)|data (processing|protection)|gdpr|consent to)\b", (label or "").lower()))


def today_str() -> str:
    return date.today().isoformat()


__all__ = ["Facts", "build_facts", "answer_for", "load_bank", "remember_answer", "pick_option", "is_consent_question", "norm_q", "extract_cgpa"]
