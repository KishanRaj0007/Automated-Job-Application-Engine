"""Job-specific resume generation.

1. Score every verified career-bank item/bullet against the job requirements.
2. Pick the most relevant content per template section (never inventing any).
3. Optionally let an AI rephrase the chosen bullets – each rewrite must pass a
   fabrication guard (no new numbers, no new technologies, similar length) or
   the original bullet is kept.
4. Render through the user's own template, compile, and iterate until the
   document exactly fills the template's page count (default: one page)."""
from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Job, Profile, ProfileItem, ResumeTemplate, ResumeVersion, Skill
from ..activity import log_activity
from ..llm.client import LLMUnavailable, chat_json
from ..llm.client import is_available as llm_available
from ..skills.extract import canonical, extract_skills, skill_def
from ..storage import save_file
from .compiler import compile_tex
from .template import SECTION_ACCEPTS, default_structure, field_signature, render_document

log = logging.getLogger("venator.resume")

MONTH_ABBR = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "June", "July", "Aug.", "Sep.", "Oct.", "Nov.", "Dec."]


def fmt_ym(ym: str) -> str:
    if not ym:
        return ""
    if ym == "Present":
        return "Present"
    m = re.match(r"(\d{4})-(\d{2})", ym)
    if m:
        return f"{MONTH_ABBR[int(m.group(2)) - 1]} {m.group(1)}"
    return ym


def dates_for(item: ProfileItem) -> str:
    if item.dates_text:
        return item.dates_text
    a, b = fmt_ym(item.start_date), fmt_ym(item.end_date)
    if a and b:
        return f"{a} – {b}"
    return a or b


def ensure_bullet_ids(bullets: list[dict]) -> list[dict]:
    out = []
    for b in bullets or []:
        b = dict(b)
        if not b.get("id"):
            b["id"] = uuid.uuid4().hex[:8]
        out.append(b)
    return out


# ---------------------------------------------------------------------------
# Template + bank loading
# ---------------------------------------------------------------------------
def load_template(db: Session, user_id: int, template_id: int | None = None) -> tuple[ResumeTemplate | None, dict]:
    tpl = None
    if template_id:
        tpl = db.scalar(select(ResumeTemplate).where(ResumeTemplate.id == template_id, ResumeTemplate.user_id == user_id))
    if tpl is None:
        tpl = db.scalar(select(ResumeTemplate).where(ResumeTemplate.user_id == user_id, ResumeTemplate.is_default.is_(True)))
    if tpl is None:
        return None, default_structure()
    return tpl, tpl.structure


def profile_dict(p: Profile | None) -> dict:
    if not p:
        return {}
    return {
        "name": p.full_name, "email": p.email, "phone": p.phone, "location": p.location, "linkedin": p.linkedin,
        "github": p.github, "portfolio": p.portfolio, "show_location_in_header": bool((p.facts or {}).get("show_location_in_header")),
    }


@dataclass
class Unit:
    item: ProfileItem
    score: float
    bullets: list[tuple[float, int, dict]] = field(default_factory=list)  # (score, original index, bullet)
    chosen: list[int] = field(default_factory=list)  # indexes into bullets (original order)


def _job_terms(job: Job | None) -> tuple[set[str], set[str], set[str]]:
    if not job:
        return set(), set(), set()
    req = job.requirements or {}
    R = {canonical(s) for s in req.get("required_skills") or []}
    P = {canonical(s) for s in req.get("preferred_skills") or []} - R
    kw = set(req.get("keywords") or [])
    return R, P, kw


def _toks(t: str) -> set[str]:
    return {w.lower().strip(".-") for w in re.findall(r"[A-Za-z][A-Za-z+#.\-]{2,}", t or "")}


def _bullet_score(text: str, item_tech: set[str], R: set[str], P: set[str], kw: set[str]) -> float:
    sk = set(extract_skills(text))
    s = 2.0 * len(sk & R) + 1.0 * len(sk & P) + 0.3 * len(_toks(text) & kw)
    if re.search(r"\d", text):
        s += 0.6  # quantified impact reads stronger
    if 60 <= len(text) <= 220:
        s += 0.2
    return s


def _item_score(item: ProfileItem, R, P, kw) -> float:
    if item.include == "always":
        return 1000.0
    text = " ".join([item.title, item.organization, " ".join(item.tech or []), " ".join(b.get("text", "") for b in item.bullets or []), (item.details or {}).get("text", "")])
    sk = {canonical(t) for t in item.tech or []} | set(extract_skills(text))
    s = 3.0 * len(sk & R) + 1.5 * len(sk & P) + 0.4 * len(_toks(text) & kw)
    if item.kind in ("experience", "internship") and (item.end_date == "Present" or "present" in (item.dates_text or "").lower()):
        s += 0.5
    if not (R or P or kw):
        s += 1.0 / (1 + item.sort_order)  # master resume: keep original order priority
    return s


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------
def assign_sections(structure: dict, items: list[ProfileItem]) -> dict[int, list[ProfileItem]]:
    secs = structure["sections"]
    out: dict[int, list[ProfileItem]] = {i: [] for i in range(len(secs))}
    for it in items:
        target = None
        for i, s in enumerate(secs):
            if s["mode"] in ("entries", "list") and it.section and it.section.strip().lower() == s["title"].strip().lower():
                target = i
                break
        if target is None:
            for i, s in enumerate(secs):
                acc = SECTION_ACCEPTS.get(s["kind"], [])
                if s["mode"] in ("entries", "list") and acc and acc[0] == it.kind:
                    target = i
                    break
        if target is None:
            for i, s in enumerate(secs):
                if s["mode"] in ("entries", "list") and it.kind in SECTION_ACCEPTS.get(s["kind"], []):
                    target = i
                    break
        if target is not None:
            out[target].append(it)
    return out


BUDGET = {
    "education": (3, 2), "experience": (5, 4), "internships": (4, 4), "projects": (3, 3),
    "leadership": (3, 2), "publications": (3, 0), "certifications": (4, 0), "achievements": (4, 0),
    "coursework": (8, 0), "other": (4, 3),
}


@dataclass
class Plan:
    sections: list[dict]  # per template section: {"mode", "units": [Unit], "pool": [Unit], "skills": [...]}
    skills_groups: list[dict]


def build_plan(structure: dict, items: list[ProfileItem], skills: list[Skill], job: Job | None) -> Plan:
    R, P, kw = _job_terms(job)
    by_sec = assign_sections(structure, items)
    plan_secs = []
    for i, sec in enumerate(structure["sections"]):
        entry = {"mode": sec["mode"], "kind": sec["kind"], "units": [], "pool": []}
        if sec["mode"] in ("entries", "list"):
            units = []
            for it in by_sec.get(i, []):
                if it.include == "never":
                    continue
                u = Unit(item=it, score=_item_score(it, R, P, kw))
                tech = {canonical(t) for t in it.tech or []}
                u.bullets = [(_bullet_score(b.get("text", ""), tech, R, P, kw), idx, b) for idx, b in enumerate(it.bullets or []) if b.get("text", "").strip() and not b.get("hidden")]
                units.append(u)
            max_items, max_bullets = BUDGET.get(sec["kind"], (4, 3))
            if sec["kind"] in ("education", "experience", "internships"):
                chosen = sorted(units, key=lambda u: u.item.sort_order)[:max_items]
                if sec["kind"] != "education" and (R or P):
                    # drop clearly irrelevant extra jobs only when we have more than 3
                    chosen = sorted(units, key=lambda u: -u.score)[:max_items]
                    chosen.sort(key=lambda u: u.item.sort_order)
            else:
                chosen = sorted(units, key=lambda u: (-u.score, u.item.sort_order))[:max_items]
            for u in chosen:
                k = max_bullets if u.item.kind != "education" else min(2, max_bullets)
                best = sorted(u.bullets, key=lambda b: (-b[0], b[1]))[:k]
                u.chosen = sorted(b[1] for b in best)
            entry["units"] = chosen
            entry["pool"] = [u for u in units if u not in chosen]
            if sec["kind"] in ("projects", "certifications", "achievements", "leadership", "other"):
                pass
            else:
                entry["units"].sort(key=lambda u: u.item.sort_order)
        plan_secs.append(entry)

    # skills
    groups: dict[str, list[tuple[float, int, str]]] = {}
    tpl_groups = []
    for sec in structure["sections"]:
        if sec["mode"] == "skills" and not sec.get("sample"):
            tpl_groups = [g["name"] for g in sec["groups"]]
    gmap = {g.lower(): g for g in tpl_groups}
    if not tpl_groups:  # default template: keep the user's own skill lines
        for s in skills:
            if s.group:
                gmap.setdefault(s.group.lower(), s.group)
    for s in sorted(skills, key=lambda s: s.sort_order):
        if s.include == "never":
            continue
        group = _resolve_group(s, gmap)
        can = canonical(s.name)
        rel = 3 if can in R else (2 if can in P else 0)
        if s.include == "always":
            rel += 5
        groups.setdefault(group, []).append((rel, s.sort_order, s.name))
    order = [g for g in tpl_groups if g in groups] + [g for g in groups if g not in tpl_groups]
    skill_groups = []
    for g in order:
        lst = groups[g]
        if R or P:
            lst = sorted(lst, key=lambda x: (-x[0], x[1]))
        names = list(dict.fromkeys(x[2] for x in lst))
        skill_groups.append({"name": g, "items": names, "scores": {x[2]: x[0] for x in lst}})
    return Plan(sections=plan_secs, skills_groups=skill_groups)


# Where a skill of a given taxonomy category goes when the template/user has no
# explicit line for it: candidate skill-line names, most specific first.
CATEGORY_TARGETS = {
    "Programming Languages": ["languages", "programming languages", "programming", "language", "technical skills", "skills"],
    "Backend": ["frameworks", "frameworks & libraries", "frameworks and libraries", "backend", "technologies", "web technologies", "technical skills", "skills"],
    "Frontend & Mobile": ["frameworks", "frameworks & libraries", "frontend", "web technologies", "technologies", "technical skills", "skills"],
    "Databases": ["databases", "database", "databases & cloud", "developer tools", "tools", "tools & platforms", "technologies", "technical skills", "skills"],
    "Cloud & DevOps": ["developer tools", "tools", "tools & platforms", "devops", "cloud & devops", "cloud", "platforms", "technologies", "technical skills", "skills"],
    "Build & Testing": ["developer tools", "tools", "tools & platforms", "testing", "technologies", "technical skills", "skills"],
    "Security": ["developer tools", "tools", "security", "technologies", "technical skills", "skills"],
    "Data & AI": ["libraries", "data & ml", "ml/ai", "ai/ml", "machine learning", "frameworks & libraries", "frameworks", "technologies", "technical skills", "skills"],
    "CS Fundamentals": ["coursework", "relevant coursework", "core subjects", "cs fundamentals", "concepts"],
    "Human Resources": ["hr skills", "skills", "core competencies", "competencies"],
    "Psychology & Counselling": ["clinical & counselling skills", "counselling skills", "skills", "core competencies"],
    "Business & General": ["other skills", "tools", "skills", "others", "additional"],
    "Soft Skills": ["soft skills", "interpersonal skills", "other skills", "others"],
}


def _resolve_group(s: Skill, gmap: dict[str, str]) -> str:
    """Pick the skill line for a skill: its own line if the template has it,
    else the closest existing line for its taxonomy category, else the category's default line."""
    if s.group and s.group.lower() in gmap:
        return gmap[s.group.lower()]
    d = skill_def(s.name)
    for cand in CATEGORY_TARGETS.get(d.category, []):
        if cand in gmap:
            return gmap[cand]
    return s.group or d.group or "Other Skills"


# ---------------------------------------------------------------------------
# Content -> render input
# ---------------------------------------------------------------------------
def _entry_for(sec: dict, u: Unit) -> dict:
    it = u.item
    tr = it.template_ref or {}
    vals = {
        "title": it.title, "organization": it.organization, "location": it.location, "dates_text": dates_for(it),
        "url": it.url, "tech": list(it.tech or []),
    }
    for k, v in (it.details or {}).items():
        if k.startswith("extra") or k == "gpa":
            vals[k] = v
    cur_sig = field_signature({**vals, "dates_text": it.dates_text or vals["dates_text"]})
    same_section = (tr.get("section") or "").lower() == sec["title"].lower()
    bullets = []
    for idx in u.chosen:
        b = it.bullets[idx]
        bullets.append({"text": b.get("text", ""), "latex": b.get("latex") if same_section else None, "orig_text": b.get("orig_text"), "lead": b.get("lead") if same_section else None})
    return {
        "macro": tr.get("macro") if same_section else None,
        "head_raw": tr.get("head_raw") if same_section else None,
        "sig": tr.get("sig"), "current_sig": cur_sig,
        "lead": tr.get("lead") if same_section and u is not None else None,
        "block": tr.get("block") if same_section else None,
        "fields": vals,
        "bullets": bullets,
    }


def _list_bullet_for(sec: dict, u: Unit) -> dict:
    it = u.item
    tr = it.template_ref or {}
    text = (it.details or {}).get("text") or ""
    if not text:
        parts = [f"**{it.title}**" if it.organization else it.title]
        if it.url:
            parts[0] = f"[{it.title}]({it.url})" if not it.organization else f"**[{it.title}]({it.url})**"
        if it.organization:
            parts.append(it.organization)
        d = dates_for(it)
        text = " — ".join(parts) + (f" ({d})" if d else "")
    same = (tr.get("section") or "").lower() == sec["title"].lower()
    return {"text": text, "latex": tr.get("latex") if same else None, "orig_text": tr.get("orig_text") if same else None}


def render_plan(structure: dict, profile: dict, plan: Plan) -> tuple[str, dict]:
    contents = []
    selection = {"sections": []}
    for sec, ps in zip(structure["sections"], plan.sections):
        if sec["mode"] == "entries":
            ents = [_entry_for(sec, u) for u in ps["units"]]
            contents.append(ents)
            selection["sections"].append({"title": sec["title"], "items": [{"id": u.item.id, "title": u.item.title, "bullets": [u.item.bullets[i].get("id") for i in u.chosen]} for u in ps["units"]]})
        elif sec["mode"] == "list":
            contents.append([_list_bullet_for(sec, u) for u in ps["units"]])
            selection["sections"].append({"title": sec["title"], "items": [{"id": u.item.id, "title": u.item.title} for u in ps["units"]]})
        elif sec["mode"] == "skills":
            tpl_groups = {g["name"]: g for g in sec.get("groups", [])} if not sec.get("sample") else {}
            groups = []
            for g in plan.skills_groups:
                raw = tpl_groups.get(g["name"])
                unchanged = bool(raw) and raw.get("raw") and raw.get("items") == g["items"]
                groups.append({"name": g["name"], "items": g["items"], "raw": raw.get("raw") if raw else "", "unchanged": unchanged})
            contents.append(groups)
            selection["sections"].append({"title": sec["title"], "skills": {g["name"]: g["items"] for g in plan.skills_groups}})
        else:
            contents.append(None)
            selection["sections"].append({"title": sec["title"], "static": True})
    return render_document(structure, profile, contents), selection


# ---------------------------------------------------------------------------
# Fit-to-page loop
# ---------------------------------------------------------------------------
def _shrink(plan: Plan) -> bool:
    """Remove the least relevant unit of content. Returns False if nothing left to cut."""
    # 1) bullets from entries with >2 bullets (projects first, then experience)
    order = ["projects", "leadership", "other", "internships", "experience"]
    best = None
    for ps in plan.sections:
        if ps["mode"] != "entries":
            continue
        pri = order.index(ps["kind"]) if ps["kind"] in order else 0
        for u in ps["units"]:
            if len(u.chosen) > 2:
                sc = {b[1]: b[0] for b in u.bullets}
                idx = min(u.chosen, key=lambda i: (sc.get(i, 0), -i))
                cand = (sc.get(idx, 0) + pri * 0.5, u, idx)
                if best is None or cand[0] < best[0]:
                    best = cand
    if best:
        best[1].chosen.remove(best[2])
        return True
    # 2) list items
    for kind in ("achievements", "certifications", "leadership", "coursework", "other"):
        for ps in plan.sections:
            if ps["mode"] == "list" and ps["kind"] == kind and len(ps["units"]) > 2:
                u = min(ps["units"], key=lambda u: u.score)
                ps["units"].remove(u)
                ps["pool"].insert(0, u)
                return True
    # 3) whole projects beyond 2
    for ps in plan.sections:
        if ps["mode"] == "entries" and ps["kind"] in ("projects", "leadership", "other") and len(ps["units"]) > 2:
            u = min(ps["units"], key=lambda u: u.score)
            ps["units"].remove(u)
            ps["pool"].insert(0, u)
            return True
    # 4) bullets down to 1 per entry
    for ps in plan.sections:
        if ps["mode"] == "entries":
            for u in sorted(ps["units"], key=lambda u: u.score):
                if len(u.chosen) > 1:
                    sc = {b[1]: b[0] for b in u.bullets}
                    u.chosen.remove(min(u.chosen, key=lambda i: sc.get(i, 0)))
                    return True
    # 5) unmatched skills from the longest group
    groups = sorted(plan.skills_groups, key=lambda g: -len(g["items"]))
    for g in groups:
        if len(g["items"]) > 4:
            zero = [n for n in g["items"] if g["scores"].get(n, 0) == 0]
            if zero:
                g["items"].remove(zero[-1])
                return True
    return False


GROW_CAP = {"projects": 4, "experience": 5, "internships": 4, "leadership": 3, "other": 3}


def _grow(plan: Plan, allow_irrelevant: bool) -> bool:
    """Add the most relevant unused content. Returns False if nothing worth adding.
    Unrelated projects/roles are only used as filler when the page is clearly empty."""
    best = None
    for ps in plan.sections:
        if ps["mode"] != "entries":
            continue
        for u in ps["units"]:
            unused = [b for b in u.bullets if b[1] not in u.chosen]
            if unused and len(u.chosen) < 6:
                b = max(unused, key=lambda b: b[0])
                cand = (b[0] + (0.3 if ps["kind"] in ("experience", "internships") else 0) + 0.5, "bullet", u, b[1])
                if best is None or cand[0] > best[0]:
                    best = cand
        cap = GROW_CAP.get(ps["kind"], 0)
        if ps["pool"] and len(ps["units"]) < cap:
            u = max(ps["pool"], key=lambda u: u.score)
            if u.score > 0 or allow_irrelevant:
                cand = (u.score * 0.6, "unit", ps, u)
                if best is None or cand[0] > best[0]:
                    best = cand
    for ps in plan.sections:
        if ps["mode"] == "list" and ps["pool"] and len(ps["units"]) < 6:
            u = max(ps["pool"], key=lambda u: u.score)
            cand = (u.score * 0.5 + 0.2, "list", ps, u)
            if best is None or cand[0] > best[0]:
                best = cand
    if not best:
        return False
    if best[1] == "bullet":
        best[2].chosen = sorted(best[2].chosen + [best[3]])
    else:
        ps, u = best[2], best[3]
        ps["pool"].remove(u)
        if best[1] == "unit":
            u.chosen = sorted(b[1] for b in sorted(u.bullets, key=lambda b: -b[0])[:2])
        ps["units"].append(u)
        if ps["kind"] not in ("projects",):
            ps["units"].sort(key=lambda x: x.item.sort_order)
    return True


def _snapshot(plan: Plan):
    return (
        [([(u, list(u.chosen)) for u in ps["units"]], list(ps["pool"])) for ps in plan.sections],
        [list(g["items"]) for g in plan.skills_groups],
    )


def _restore(plan: Plan, snap) -> None:
    secs, groups = snap
    for ps, (units, pool) in zip(plan.sections, secs):
        ps["units"] = [u for u, _ in units]
        for u, ch in units:
            u.chosen = list(ch)
        ps["pool"] = list(pool)
    for g, items in zip(plan.skills_groups, groups):
        g["items"] = list(items)


def fit_and_compile(structure: dict, profile: dict, plan: Plan, target_pages: int, max_compiles: int = 14):
    tex, sel = render_plan(structure, profile, plan)
    res = compile_tex(tex)
    compiles = 1
    if not res.ok:
        return tex, sel, res, compiles
    while res.pages > target_pages and compiles < max_compiles:
        if not _shrink(plan):
            break
        tex, sel = render_plan(structure, profile, plan)
        res = compile_tex(tex)
        compiles += 1
        if not res.ok:
            return tex, sel, res, compiles
    # grow while there is room (keeps the page looking full, like a hand-made resume)
    while res.ok and res.pages == target_pages and res.fill < 0.88 and compiles < max_compiles:
        snap = _snapshot(plan)
        if not _grow(plan, allow_irrelevant=res.fill < 0.7):
            break
        tex2, sel2 = render_plan(structure, profile, plan)
        res2 = compile_tex(tex2)
        compiles += 1
        if not res2.ok or res2.pages > target_pages:
            _restore(plan, snap)
            break
        tex, sel, res = tex2, sel2, res2
    return tex, sel, res, compiles


# ---------------------------------------------------------------------------
# AI rewrite with fabrication guard
# ---------------------------------------------------------------------------
REWRITE_PROMPT = """You tailor resume bullet points to a job WITHOUT changing facts.
Rules (strict):
- Keep every number, metric, technology, organisation and claim exactly as true as the original.
- Never add a skill, tool, number or responsibility that is not already in the original bullet or its listed tech stack.
- You may reorder clauses, use the job's terminology for things ALREADY present (e.g. "REST API" vs "RESTful service"),
  start with a strong action verb, and make it concise (max ~200 characters).
- If a bullet cannot be improved honestly, return it unchanged.
Return JSON: {"bullets":[{"id":"...","text":"..."}]}"""

_NUM_RX = re.compile(r"\d+(?:[.,]\d+)?")


def guard_rewrite(original: str, new: str, allowed_skills: set[str]) -> tuple[bool, str]:
    if not new or not new.strip():
        return False, "empty"
    o, n = original.strip(), new.strip()
    if len(n) > max(240, int(len(o) * 1.5)) or len(n) < len(o) * 0.55:
        return False, "length changed too much"
    onums = set(x.replace(",", "") for x in _NUM_RX.findall(o))
    nnums = set(x.replace(",", "") for x in _NUM_RX.findall(n))
    if not nnums <= onums:
        return False, f"introduced numbers {sorted(nnums - onums)}"
    osk = set(extract_skills(o))
    nsk = set(extract_skills(n))
    extra = {s for s in nsk - osk if s not in allowed_skills}
    if extra:
        return False, f"introduced skills {sorted(extra)}"
    if re.search(r"\b(I|me|my|we|our)\b", n):
        return False, "first person"
    return True, ""


def ai_rewrite(plan: Plan, job: Job, user_skills: set[str]) -> list[dict]:
    req = job.requirements or {}
    targets = []
    for ps in plan.sections:
        if ps["mode"] != "entries":
            continue
        for u in ps["units"]:
            if u.item.kind == "education":
                continue
            for i in u.chosen:
                b = u.item.bullets[i]
                targets.append((u, i, b))
    if not targets:
        return []
    payload = [{"id": f"{u.item.id}:{b.get('id') or i}", "text": b.get("text", ""), "tech": list(u.item.tech or [])} for u, i, b in targets[:16]]
    msg = (
        f"JOB: {job.title} at {job.company_name}\nKEY REQUIREMENTS: {', '.join((req.get('required_skills') or [])[:15])}\n"
        f"NICE TO HAVE: {', '.join((req.get('preferred_skills') or [])[:10])}\nKEYWORDS: {', '.join((req.get('keywords') or [])[:15])}\n\n"
        f"BULLETS:\n{__import__('json').dumps(payload, ensure_ascii=False)}"
    )
    try:
        data = chat_json([{"role": "system", "content": REWRITE_PROMPT}, {"role": "user", "content": msg}], purpose="bullet_rewrite", max_tokens=2500, temperature=0.3)
    except (LLMUnavailable, ValueError) as e:
        log.info("rewrite skipped: %s", e)
        return []
    new_by_id = {str(x.get("id")): x.get("text", "") for x in (data.get("bullets") if isinstance(data, dict) else data) or [] if isinstance(x, dict)}
    rewrites = []
    for u, i, b in targets[:16]:
        key = f"{u.item.id}:{b.get('id') or i}"
        new = new_by_id.get(key)
        if not new or new.strip() == b.get("text", "").strip():
            continue
        allowed = {canonical(t) for t in u.item.tech or []} | user_skills
        ok, why = guard_rewrite(b.get("text", ""), new, allowed)
        if ok:
            nb = dict(b)
            nb["orig_text"] = nb.get("orig_text") if nb.get("orig_text") is not None else nb.get("text")
            nb["text"] = new.strip()
            nb["latex"] = None
            u.item.bullets = list(u.item.bullets)  # detach (never persisted – we only render)
            u.item.bullets[i] = nb
            rewrites.append({"item_id": u.item.id, "before": b.get("text", ""), "after": new.strip()})
        else:
            rewrites.append({"item_id": u.item.id, "before": b.get("text", ""), "after": None, "rejected": why})
    return rewrites


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def generate_resume(
    db: Session,
    user_id: int,
    job: Job | None = None,
    user_job_id: int | None = None,
    label: str = "",
    use_ai: bool = True,
    template_id: int | None = None,
    kind: str = "tailored",
) -> ResumeVersion:
    tpl, structure = load_template(db, user_id, template_id)
    prof = db.get(Profile, user_id)
    items = db.scalars(select(ProfileItem).where(ProfileItem.user_id == user_id, ProfileItem.verified.is_(True)).order_by(ProfileItem.sort_order, ProfileItem.id)).all()
    # work on detached copies so AI rewrites never touch the career bank
    for it in items:
        db.expunge(it)
        it.bullets = ensure_bullet_ids(it.bullets)
    skills = db.scalars(select(Skill).where(Skill.user_id == user_id).order_by(Skill.sort_order, Skill.id)).all()
    plan = build_plan(structure, items, skills, job)
    rewrites: list[dict] = []
    method = "rules"
    if job is not None and use_ai and llm_available():
        rewrites = ai_rewrite(plan, job, {canonical(s.name) for s in skills})
        if any(r.get("after") for r in rewrites):
            method = "llm"
    target = tpl.target_pages if tpl else 1
    tex, selection, res, compiles = fit_and_compile(structure, profile_dict(prof), plan, target)
    rv = ResumeVersion(
        user_id=user_id, user_job_id=user_job_id, job_id=job.id if job else None, template_id=tpl.id if tpl else None,
        label=label or (f"{job.company_name} – {job.title}" if job else "Master resume"), kind=kind, tex_source=tex,
        selection=selection, rewrites=rewrites, keywords=sorted(_job_terms(job)[0])[:30] if job else [], method=method,
    )
    if res.ok:
        name = re.sub(r"[^A-Za-z0-9]+", "_", f"{(prof.full_name if prof else 'Resume')}_{job.company_name if job else 'Master'}").strip("_")[:80]
        sf = save_file(db, user_id, f"{name}.pdf", res.pdf, "application/pdf")
        rv.pdf_file_id = sf.id
        rv.pages = res.pages
        rv.status = "ok"
        if res.pages > target:
            rv.error = (f"Needs {res.pages} pages even with the fewest items allowed (template target: {target}). Fonts and spacing are never "
                        "shrunk – hide a few items or bullets in your career profile, or raise the template's page target.")
    else:
        rv.status = "failed"
        rv.error = (res.error + "\n" + res.log_excerpt).strip()[:4000]
    prev = db.scalar(select(ResumeVersion).where(ResumeVersion.user_id == user_id, ResumeVersion.user_job_id == user_job_id, ResumeVersion.kind == kind).order_by(ResumeVersion.id.desc())) if user_job_id else None
    if prev:
        rv.parent_id = prev.id
    db.add(rv)
    db.commit()
    log_activity(
        "resume", "generated" if res.ok else "failed",
        f"Resume {'generated' if res.ok else 'FAILED'}: {rv.label} ({res.pages} page(s), {compiles} compile(s), {len([r for r in rewrites if r.get('after')])} AI-polished bullets)",
        user_id=user_id, level="info" if res.ok else "error", data={"resume_version_id": rv.id, "job_id": job.id if job else None},
    )
    return rv
