"""Builds the per-user matching context from the career bank (one DB pass)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import CompanyList, Company, Profile, ProfileItem, Skill
from ..discovery.normalize import norm_company
from ..parsing.fields import DEGREE_LEVEL, extract_branch, months_between, normalize_degree, split_date_range
from ..skills.extract import canonical, expand_implied, extract_skills

_TOKEN_RX = re.compile(r"[a-z][a-z+#.\-]{2,}")


@dataclass
class ItemInfo:
    id: int
    kind: str
    title: str
    organization: str
    skills: set[str]
    tokens: set[str]
    bullets: list[dict]


@dataclass
class UserContext:
    user_id: int
    skills: set[str] = field(default_factory=set)  # canonical incl. implied
    declared_skills: set[str] = field(default_factory=set)
    degree: str = ""
    degree_level: int = -1
    branch: str = ""
    grad_year: int | None = None
    cgpa: float | None = None
    cgpa_scale: float = 10.0
    percentage: float | None = None
    active_backlogs: int | None = None
    experience_years: float = 0.0
    internship_months: int = 0
    tokens: set[str] = field(default_factory=set)
    items: list[ItemInfo] = field(default_factory=list)
    whitelist: set[str] = field(default_factory=set)
    blacklist: set[str] = field(default_factory=set)
    needs_sponsorship: bool | None = None
    location: str = ""
    company_types: dict[str, str] = field(default_factory=dict)


def tokens_of(text: str) -> set[str]:
    return {t.strip(".-") for t in _TOKEN_RX.findall((text or "").lower())}


def build_context(db: Session, user_id: int) -> UserContext:
    ctx = UserContext(user_id=user_id)
    prof = db.get(Profile, user_id)
    facts = (prof.facts if prof else {}) or {}
    ctx.location = prof.location if prof else ""
    skills = db.scalars(select(Skill).where(Skill.user_id == user_id, Skill.include != "never")).all()
    declared = {canonical(s.name) for s in skills}
    items = db.scalars(select(ProfileItem).where(ProfileItem.user_id == user_id, ProfileItem.verified.is_(True), ProfileItem.include != "never")).all()
    corpus = [" ".join(declared)]
    exp_months = 0
    intern_months = 0
    best_edu = None
    for it in items:
        bullets_text = " ".join(b.get("text", "") for b in (it.bullets or []))
        text = f"{it.title} {it.organization} {' '.join(it.tech or [])} {bullets_text} {(it.details or {}).get('text', '')}"
        sk = {canonical(t) for t in (it.tech or [])} | set(extract_skills(text))
        ctx.items.append(ItemInfo(it.id, it.kind, it.title, it.organization, sk, tokens_of(text), it.bullets or []))
        corpus.append(text)
        declared |= {canonical(t) for t in (it.tech or [])}
        if it.kind in ("experience", "internship"):
            start, end = it.start_date, it.end_date
            if not start and it.dates_text:
                start, end = split_date_range(it.dates_text)
            m = months_between(start, end) if start else 0
            if it.kind == "experience" and not re.search(r"\bintern", it.title or "", re.I):
                exp_months += m
            else:
                intern_months += m
        if it.kind == "education":
            d = it.details or {}
            deg = d.get("degree") or normalize_degree(it.title)
            lvl = DEGREE_LEVEL.get(deg, -1)
            if best_edu is None or lvl > best_edu[0]:
                best_edu = (lvl, deg, d, it)
    mentioned = set()
    for t in corpus:
        mentioned |= set(extract_skills(t))
    ctx.declared_skills = declared
    ctx.skills = expand_implied(declared | mentioned)
    ctx.tokens = set().union(*[tokens_of(t) for t in corpus]) if corpus else set()
    ctx.experience_years = round(exp_months / 12.0, 2)
    ctx.internship_months = intern_months
    if best_edu:
        lvl, deg, d, it = best_edu
        ctx.degree, ctx.degree_level = deg, lvl
        ctx.branch = d.get("branch") or extract_branch(it.title)
        gy = d.get("grad_year")
        if not gy:
            s, e = split_date_range(it.dates_text or "")
            gy = int((e or s)[:4]) if (e or s) and (e or s)[:4].isdigit() else None
        ctx.grad_year = int(gy) if gy else None
        if d.get("cgpa"):
            ctx.cgpa = float(d["cgpa"])
            ctx.cgpa_scale = float(d.get("cgpa_scale") or 10)
        if d.get("percentage"):
            ctx.percentage = float(d["percentage"])
    # explicit facts override parsed values
    if facts.get("graduation_year"):
        ctx.grad_year = int(facts["graduation_year"])
    if facts.get("cgpa"):
        ctx.cgpa = float(facts["cgpa"])
    if facts.get("degree"):
        ctx.degree = facts["degree"]
        ctx.degree_level = DEGREE_LEVEL.get(ctx.degree, ctx.degree_level)
    if facts.get("branch"):
        ctx.branch = facts["branch"]
    if facts.get("active_backlogs") not in (None, ""):
        try:
            ctx.active_backlogs = int(facts["active_backlogs"])
        except (TypeError, ValueError):
            pass
    if facts.get("total_experience_years") not in (None, ""):
        try:
            ctx.experience_years = float(facts["total_experience_years"])
        except (TypeError, ValueError):
            pass
    if facts.get("needs_sponsorship") is not None:
        ctx.needs_sponsorship = bool(facts.get("needs_sponsorship"))
    rows = db.execute(select(CompanyList, Company).join(Company, Company.id == CompanyList.company_id).where(CompanyList.user_id == user_id)).all()
    for cl, comp in rows:
        if cl.list_type == "whitelist":
            ctx.whitelist.add(comp.norm_name)
        elif cl.list_type == "blacklist":
            ctx.blacklist.add(comp.norm_name)
    ctx.company_types = {n: t for n, t in db.execute(select(Company.norm_name, Company.company_type).where(Company.company_type != "")).all()}
    return ctx


def apply_profile_overrides(ctx: UserContext, config: dict) -> UserContext:
    """Education fields set in a job profile override the career bank."""
    edu = (config or {}).get("education") or {}
    if edu.get("grad_year"):
        ctx.grad_year = int(edu["grad_year"])
    if edu.get("degree"):
        ctx.degree = edu["degree"]
        ctx.degree_level = DEGREE_LEVEL.get(ctx.degree, ctx.degree_level)
    if edu.get("branch"):
        ctx.branch = edu["branch"]
    if edu.get("cgpa"):
        ctx.cgpa = float(edu["cgpa"])
    if edu.get("backlogs") not in (None, ""):
        ctx.active_backlogs = int(edu["backlogs"])
    for c in (config or {}).get("companies_preferred") or []:
        ctx.whitelist.add(norm_company(c))
    for c in (config or {}).get("companies_excluded") or []:
        ctx.blacklist.add(norm_company(c))
    return ctx
