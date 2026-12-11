"""Explainable job-to-profile scoring.

Score (0-100) = skills 40 + role alignment 25 + content similarity 15 +
experience fit 10 + preference fit 10. Missing skills never disqualify (the
user asked for optimistic matching); only hard eligibility rules do:
experience requirement, graduation year, degree level, explicitly strict
branch, CGPA/percentage cut-offs, backlogs, blacklisted companies."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..discovery.normalize import location_fit, norm_company
from ..parsing.fields import DEGREE_LEVEL
from ..skills.extract import match_skills
from .context import UserContext, tokens_of
from .domains import domain_def

BACHELOR = {"B.Tech", "B.E.", "BCA", "BBA", "B.Sc", "B.A.", "B.Com", "Bachelor's"}
MASTER = {"M.Tech", "M.E.", "MCA", "MBA", "M.Sc", "M.A.", "M.Com", "Master's", "M.Phil"}
ENGINEERING = {"B.Tech", "B.E."}

BRANCH_ALIASES = {
    "CSE": ["computer science", "cse", "cs", "computer engineering"],
    "IT": ["information technology", "it"],
    "ECE": ["electronics and communication", "ece", "electronics"],
    "EEE": ["electrical and electronics", "eee", "electrical"],
    "Mechanical": ["mechanical"],
    "Civil": ["civil"],
    "MCA": ["mca", "computer application"],
    "BCA": ["bca", "computer application"],
}


@dataclass
class MatchResult:
    score: float
    eligibility: str
    recommendation: str
    matched_skills: list[str] = field(default_factory=list)
    partial_skills: list[list[str]] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    relevant_items: list[dict] = field(default_factory=list)
    strengths: list[str] = field(default_factory=list)
    concerns: list[str] = field(default_factory=list)
    rejection_reasons: list[str] = field(default_factory=list)
    preference_issues: list[str] = field(default_factory=list)
    breakdown: dict = field(default_factory=dict)
    freshness: float = 0.0
    rank: float = 0.0

    def as_dict(self) -> dict:
        return {
            "matched_skills": self.matched_skills, "partial_skills": self.partial_skills, "missing_skills": self.missing_skills,
            "relevant_items": self.relevant_items, "strengths": self.strengths, "concerns": self.concerns,
            "rejection_reasons": self.rejection_reasons, "preference_issues": self.preference_issues,
            "breakdown": self.breakdown, "freshness": round(self.freshness, 3),
        }


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def freshness(posted_at: datetime | None, first_seen: datetime | None) -> float:
    ref = posted_at or first_seen
    if not ref:
        return 0.3
    age_h = max(0.0, (_now() - ref).total_seconds() / 3600)
    if age_h <= 24:
        return 1.0
    if age_h <= 72:
        return 0.8
    if age_h <= 168:
        return 0.6
    if age_h <= 336:
        return 0.35
    if age_h <= 720:
        return 0.15
    return 0.05


GENERIC_TITLE_WORDS = {
    "engineer", "engineering", "engineers", "developer", "developers", "development", "intern", "internship", "trainee", "associate", "junior", "jr",
    "graduate", "executive", "specialist", "analyst", "member", "technical", "staff", "of", "the", "and", "for", "i", "ii", "iii", "apprentice",
    "fresher", "entry", "level", "lead", "senior", "sr", "manager", "officer", "assistant", "consultant", "remote", "hybrid", "full", "time",
    "part", "contract", "role", "position", "opening", "job", "new", "grad", "team", "systems", "system", "application", "applications",
}
TECH_DOMAINS = {"Java Backend", "Spring Boot", "Software Development Engineer", "Full-stack Development", "Frontend Development", "Data Science & ML",
                "DevOps & Cloud", "QA & Testing", "Mobile Development"}
# titles that share words with software roles but are a different discipline
NON_SOFTWARE_RX = re.compile(
    r"\b(hardware|mechanical|civil|electrical|chemical|geotechnical|structural|thermal|vlsi|asic|fpga|chip|silicon|analog|rf|signal integrity|pcb|"
    r"manufacturing|production|maintenance|hvac|plumbing|construction|site engineer|field engineer|service engineer|inspection|procurement|mining|"
    r"sales|gtm|go-to-market|marketing|account executive|business development|teacher|faculty|professor|tutor|nurse|pharma|mechatronics|"
    r"data center|datacenter|facilities|power systems|substation|automobile|biomedical|petroleum|metallurg|instrumentation)\b", re.I)
SENIOR_RX = re.compile(
    r"\b(senior|sr\.?|(?<!technical )staff|principal|lmts|smts|pmts|architect|director|head of|vice president|vp|distinguished|fellow|"
    r"team lead|tech lead|technical lead|lead (?:engineer|developer|software|data|backend|frontend)|engineering manager|mgr|"
    r"(?:engineer|developer|sde|swe)[\s-]*\(?(?:iii|iv|v|3|4|5|l[4-9])\)?|level[\s-]*[3-9]|l[5-9])\b", re.I)
_RX_CACHE: dict[str, re.Pattern] = {}


def has_term(term: str, text: str) -> bool:
    """Whole-word(ish) containment: 'mts' must not match 'investments'."""
    term = term.strip().lower()
    if not term:
        return False
    rx = _RX_CACHE.get(term)
    if rx is None:
        rx = _RX_CACHE[term] = re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])")
    return bool(rx.search(text))


def excluded_by(keyword: str, title: str) -> bool:
    k = keyword.strip().lower()
    if k == "staff" and "technical staff" in title:
        return False  # "Member of Technical Staff" is an entry-level title
    return has_term(k, title)


def is_senior_title(title: str) -> bool:
    return bool(SENIOR_RX.search(title or ""))


def wants_junior(config: dict) -> bool:
    exp = config.get("experience") or {}
    mx = exp.get("max")
    if exp.get("preset") in ("fresher", "0-1", "1-2"):
        return True
    try:
        return mx is not None and float(mx) <= 2
    except (TypeError, ValueError):
        return False


def _role_alignment(title: str, desc: str, config: dict) -> tuple[float, str]:
    t = f" {title.lower()} "
    domains = config.get("domains") or []
    custom_titles = [x.lower() for x in (config.get("titles") or [])]
    keywords = [x.lower() for x in (config.get("keywords") or [])]
    if not domains and not custom_titles and not keywords:
        return 0.6, ""
    for kw in custom_titles + keywords:
        if kw and has_term(kw, t):
            return 1.0, f"Title contains '{kw}'"
    best, why = 0.1, ""
    toks = set(re.findall(r"[a-z+#]+", t))
    other_discipline = bool(NON_SOFTWARE_RX.search(title or ""))
    for d in domains:
        dd = domain_def(d)
        for kw in dd["titles"]:
            if has_term(kw, t):
                return 1.0, f"Title matches your '{d}' domain"
        if other_discipline and (d in TECH_DOMAINS):
            continue
        for kw in dd["titles"]:
            kt = set(re.findall(r"[a-z+#]+", kw))
            distinctive = (kt & toks) - GENERIC_TITLE_WORDS
            if kt and distinctive and len(kt & toks) / len(kt) >= 0.5 and best < 0.6:
                best, why = 0.6, f"Title is close to your '{d}' domain"
    if best >= 0.6 or other_discipline:
        return best, why
    d = desc.lower()[:4000]
    for dname in domains:
        for kw in domain_def(dname)["titles"][:6]:
            if len(kw.strip()) > 3 and has_term(kw, d) and best < 0.4:
                best, why = 0.4, f"Description mentions '{kw.strip()}'"
    for kw in keywords:
        if kw and has_term(kw, d) and best < 0.45:
            best, why = 0.45, f"Description mentions '{kw}'"
    return best, why


def _degree_ok(user_deg: str, user_lvl: int, req: list[str], any_grad: bool) -> bool | None:
    if any_grad or not req:
        return None
    if not user_deg:
        return None
    for r in req:
        if r == user_deg:
            return True
        if r in ENGINEERING and user_deg in ENGINEERING:
            return True
        if r == "Bachelor's" and (user_deg in BACHELOR or user_lvl >= 3):
            return True
        if r == "Master's" and (user_deg in MASTER or user_lvl >= 4):
            return True
        if r in BACHELOR and user_lvl > DEGREE_LEVEL.get(r, 3) and user_deg in MASTER:
            return True  # higher degree usually acceptable
    return False


def _branch_ok(user_branch: str, req: list[str], strict: bool) -> bool | None:
    if not req or not strict:
        return None  # liberal: "related branches" etc. -> all B.Tech branches OK
    ub = (user_branch or "").lower()
    if not ub:
        return None
    for r in req:
        for alias in BRANCH_ALIASES.get(r, [r.lower()]):
            if re.search(r"\b" + re.escape(alias) + r"\b", ub):
                return True
    return False


def score_job(ctx: UserContext, job, config: dict) -> MatchResult:
    """job: models.Job (or any object with the same attributes)."""
    req = job.requirements or {}
    title = job.title or ""
    desc = job.description or ""
    R = req.get("required_skills") or []
    P = req.get("preferred_skills") or []
    # preference-provided skills count as "wanted" too
    m_r, p_r, x_r = match_skills(ctx.skills, R)
    m_p, p_p, x_p = match_skills(ctx.skills, P)
    if R:
        cov_r = (len(m_r) + 0.5 * len(p_r)) / len(R)
        cov_p = (len(m_p) + 0.5 * len(p_p)) / len(P) if P else cov_r
        s_skill = 0.8 * cov_r + 0.2 * cov_p
    elif P:
        s_skill = 0.5 + 0.5 * (len(m_p) + 0.5 * len(p_p)) / len(P)
    else:
        s_skill = 0.5
    want = config.get("required_skills") or []
    if want:
        jd_has = [w for w in want if w.lower() in desc.lower() or w.lower() in title.lower()]
        s_skill = 0.85 * s_skill + 0.15 * (len(jd_has) / len(want))

    s_role, role_why = _role_alignment(title, desc, config)

    jd_kw = set(req.get("keywords") or []) or tokens_of(title + " " + desc[:3000])
    s_sim = len(jd_kw & ctx.tokens) / max(len(jd_kw), 1)
    s_sim = min(1.0, s_sim * 1.6)

    res = MatchResult(score=0, eligibility="unknown", recommendation="skip")
    checked = 0
    unknown = 0

    # ---- experience (MUST) ----
    exp_min = req.get("experience_min")
    if exp_min is None:
        exp_min = job.experience_min
    user_exp = ctx.experience_years
    pref_exp = (config.get("experience") or {})
    pref_max = pref_exp.get("max")
    s_exp = 0.8
    if exp_min is not None:
        checked += 1
        allowance = 0.5 + (0.25 if ctx.internship_months >= 6 else 0)
        if exp_min <= user_exp + allowance:
            s_exp = 1.0
            if exp_min > 0:
                res.strengths.append(f"Meets the {exp_min:g}+ year experience requirement")
        else:
            s_exp = 0.0
            res.rejection_reasons.append(f"Requires {exp_min:g}+ years of experience (you have {user_exp:g})")
        if pref_max is not None and exp_min > float(pref_max) + 0.5:
            res.preference_issues.append(f"Experience {exp_min:g}+ yrs is above your preferred range")

    # ---- graduation year ----
    years = req.get("grad_years") or []
    if years:
        checked += 1
        if ctx.grad_year is None:
            unknown += 1
            res.concerns.append(f"Open to {', '.join(map(str, years))} graduates – add your graduation year")
        elif ctx.grad_year in years:
            res.strengths.append(f"Graduation year {ctx.grad_year} is eligible")
        else:
            res.rejection_reasons.append(f"Only for {', '.join(map(str, years))} graduates (you: {ctx.grad_year})")

    # ---- degree / branch ----
    deg_ok = _degree_ok(ctx.degree, ctx.degree_level, req.get("degrees") or [], bool(req.get("any_graduate")))
    if deg_ok is False:
        res.rejection_reasons.append(f"Requires {' / '.join(req.get('degrees'))} (you: {ctx.degree})")
    elif deg_ok is True:
        checked += 1
    elif req.get("degrees") and not ctx.degree:
        unknown += 1
    br_ok = _branch_ok(ctx.branch, req.get("branches") or [], bool(req.get("branch_strict")))
    if br_ok is False:
        res.rejection_reasons.append(f"Restricted to {', '.join(req.get('branches'))} branches")
    elif req.get("branches") and not req.get("branch_strict"):
        res.strengths.append("Open to related branches")

    # ---- CGPA / percentage / backlogs ----
    if req.get("cgpa_min"):
        checked += 1
        need = float(req["cgpa_min"])
        if ctx.cgpa is None:
            unknown += 1
            res.concerns.append(f"Requires CGPA ≥ {need:g} – add your CGPA")
        else:
            cg10 = ctx.cgpa * (10 / ctx.cgpa_scale) if ctx.cgpa_scale and ctx.cgpa_scale != 10 else ctx.cgpa
            if cg10 + 1e-6 >= need:
                res.strengths.append(f"CGPA {ctx.cgpa:g} meets the {need:g} cut-off")
            else:
                res.rejection_reasons.append(f"Requires CGPA ≥ {need:g} (you: {ctx.cgpa:g})")
    if req.get("percentage_min"):
        need = float(req["percentage_min"])
        pct = ctx.percentage or (ctx.cgpa * 9.5 if ctx.cgpa else None)
        if pct is not None and pct + 0.01 < need:
            res.rejection_reasons.append(f"Requires {need:g}% (you: ~{pct:.0f}%)")
    if req.get("backlogs_allowed") is False:
        checked += 1
        if ctx.active_backlogs is None:
            unknown += 1
        elif ctx.active_backlogs > 0:
            res.rejection_reasons.append("No active backlogs allowed")

    # ---- company lists ----
    cnorm = norm_company(job.company_name)
    whitelisted = cnorm in ctx.whitelist
    if cnorm in ctx.blacklist:
        res.rejection_reasons.append("Company is on your blacklist")
    if whitelisted:
        res.strengths.append("Preferred (whitelisted) company")

    # ---- preference fit ----
    s_pref_parts = []
    jtypes = config.get("job_types") or []
    if jtypes:
        ok = (job.job_type or "full_time") in jtypes or (job.job_type == "trainee" and ("full_time" in jtypes or "trainee" in jtypes))
        s_pref_parts.append(1.0 if ok else 0.0)
        if not ok:
            res.preference_issues.append(f"Job type '{job.job_type}' not in your preferences")
    wp = config.get("workplace") or []
    if wp and job.workplace != "unknown":
        ok = job.workplace in wp
        s_pref_parts.append(1.0 if ok else 0.2)
        if not ok:
            res.preference_issues.append(f"{job.workplace.title()} role (you prefer {', '.join(wp)})")
    loc_status, loc_why = location_fit(job.location or "", job.country or "", job.workplace or "unknown", config)
    if loc_status == "no":
        s_pref_parts.append(0.0)
        res.preference_issues.append(loc_why or f"Location '{job.location or job.country}' outside your preferences")
    elif loc_status == "city":
        s_pref_parts.append(0.5)
        res.preference_issues.append(loc_why)
    elif loc_status == "ok":
        s_pref_parts.append(1.0)
    else:
        res.concerns.append("Location not stated clearly – check before applying")
    comp = config.get("compensation") or {}
    if comp.get("mode") == "paid" and job.salary_max == 0:
        s_pref_parts.append(0.0)
        res.preference_issues.append("Unpaid")
    if comp.get("min_amount") and job.salary_max:
        want_amt = float(comp["min_amount"])
        period = comp.get("period", "month")
        have = job.salary_max
        if job.salary_period and job.salary_period != period:
            have = have / 12 if (job.salary_period == "year" and period == "month") else (have * 12 if job.salary_period == "month" and period == "year" else have)
        if (not comp.get("currency") or not job.salary_currency or comp.get("currency") == job.salary_currency):
            ok = have >= want_amt
            s_pref_parts.append(1.0 if ok else 0.2)
            if not ok:
                res.preference_issues.append(f"Pay below your minimum ({job.salary_text or int(job.salary_max)})")
    ctypes = [t.lower() for t in (config.get("company_types") or [])]
    ctype = ctx.company_types.get(cnorm, "")
    if ctypes and ctype:
        if ctype in ctypes:
            s_pref_parts.append(1.0)
            res.strengths.append(f"{'MNC' if ctype == 'mnc' else ctype.title()} company, as you prefer")
        else:
            s_pref_parts.append(0.5)
            res.concerns.append(f"{'An MNC' if ctype == 'mnc' else 'A ' + ctype} company (you prefer {', '.join(ctypes)})")
    if config.get("visa_sponsorship") and job.country and job.country != "India":
        if re.search(r"(no|not|unable to|cannot|can't) (provide |offer )?(visa )?sponsor", desc, re.I):
            res.rejection_reasons.append("Does not sponsor visas")
    excl = [k.lower() for k in (config.get("exclude_keywords") or []) if k]
    for k in excl:
        if excluded_by(k, title.lower()):
            res.preference_issues.append(f"Title contains excluded keyword '{k}'")
            s_pref_parts.append(0.0)
    if wants_junior(config) and is_senior_title(title) and not any(excluded_by(k, title.lower()) for k in excl):
        res.preference_issues.append("Senior-level title (you are looking for entry-level roles)")
        s_pref_parts.append(0.0)
    s_pref = sum(s_pref_parts) / len(s_pref_parts) if s_pref_parts else 0.8

    score = 40 * s_skill + 25 * s_role + 15 * s_sim + 10 * s_exp + 10 * s_pref
    if whitelisted:
        score = min(100.0, score + 4)
    res.score = round(max(0.0, min(100.0, score)), 1)
    res.breakdown = {
        "skills": round(40 * s_skill, 1), "role": round(25 * s_role, 1), "similarity": round(15 * s_sim, 1),
        "experience": round(10 * s_exp, 1), "preferences": round(10 * s_pref, 1), "role_reason": role_why,
    }
    res.matched_skills = m_r + [s for s in m_p if s not in m_r]
    res.partial_skills = [[w, h] for w, h in p_r + p_p]
    res.missing_skills = x_r + [s for s in x_p if s not in x_r]
    if R:
        res.strengths.insert(0, f"Matches {len(m_r)}/{len(R)} required skills" + (f" (+{len(p_r)} related)" if p_r else ""))
    if role_why:
        res.strengths.append(role_why)
    if s_role < 0.4:
        res.preference_issues.append("Role is outside your chosen domains")

    # relevant projects / experience
    job_sk = set(R + P)
    rel = []
    for it in ctx.items:
        if it.kind not in ("project", "experience", "internship", "certification", "leadership"):
            continue
        ov = it.skills & job_sk
        kw = it.tokens & jd_kw
        s = 2 * len(ov) + 0.3 * len(kw)
        if s >= 1.5:
            rel.append((s, it, ov))
    rel.sort(key=lambda x: -x[0])
    res.relevant_items = [{"id": it.id, "kind": it.kind, "title": it.title, "organization": it.organization, "skills": sorted(ov)[:6]} for s, it, ov in rel[:4]]
    for s, it, ov in rel[:2]:
        if ov:
            res.strengths.append(f"{'Project' if it.kind == 'project' else it.kind.title()} '{it.title}' uses {', '.join(sorted(ov)[:3])}")

    # eligibility
    if res.rejection_reasons:
        res.eligibility = "ineligible"
    elif checked and not unknown:
        res.eligibility = "eligible"
    else:
        res.eligibility = "likely"
    min_score = float(config.get("min_score") or 55)
    if res.eligibility == "ineligible":
        res.recommendation = "skip"
    elif res.score >= min_score and not res.preference_issues:
        res.recommendation = "apply"
    elif res.score >= min_score - 12:
        res.recommendation = "consider"
    else:
        res.recommendation = "skip"

    res.freshness = freshness(job.posted_at, job.first_seen_at)
    urgency = 0.0
    window = config.get("deadline_within_days")
    if job.deadline:
        days = (job.deadline - _now()).total_seconds() / 86400
        if window and 0 <= days <= float(window):
            # user asked to prioritise jobs closing within N days
            urgency = max(0.4, 1.0 - days / max(float(window), 1.0))
            res.strengths.append(f"Closes in {max(0, round(days))} day(s) – prioritised")
        elif 0 <= days <= 3:
            urgency = 1.0
        elif days <= 7:
            urgency = 0.6
        elif days <= 14:
            urgency = 0.3
        elif days < 0:
            res.concerns.append("Deadline has passed")
            urgency = -1.0
    elig_adj = {"eligible": 6, "likely": 0, "ineligible": -60, "unknown": 0}[res.eligibility]
    res.rank = round(0.62 * res.score + 25 * res.freshness + 8 * urgency + (8 if whitelisted else 0) + elig_adj - 4 * len(res.preference_issues), 2)
    return res


def prefilter(ctx: UserContext, job, config: dict) -> bool:
    """Cheap relevance gate before full scoring/AI analysis. Postings that fail
    it for every active job profile are never stored."""
    cnorm = norm_company(job.company_name)
    if cnorm in ctx.blacklist:
        return False
    title = (job.title or "").lower()
    for k in config.get("exclude_keywords") or []:
        if k and excluded_by(k, title):
            return False
    if wants_junior(config) and is_senior_title(title):
        return False
    jtypes = config.get("job_types") or []
    if jtypes:
        jt = job.job_type or "full_time"
        if jt not in jtypes and not (jt == "trainee" and "full_time" in jtypes) and not (jt == "full_time" and "trainee" in jtypes and "intern" not in title):
            return False
    loc_status, _ = location_fit(getattr(job, "location", "") or "", getattr(job, "country", "") or "", getattr(job, "workplace", "") or "unknown", config)
    if loc_status == "no":
        return False
    s_role, _ = _role_alignment(job.title or "", job.description or "", config)
    if s_role >= 0.6:
        return True
    req = job.requirements or {}
    m, p, _ = match_skills(ctx.skills, (req.get("required_skills") or [])[:15])
    return s_role >= 0.4 and (len(m) + 0.5 * len(p)) >= 2
