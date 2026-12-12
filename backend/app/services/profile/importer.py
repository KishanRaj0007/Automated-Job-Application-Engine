"""Uploaded documents -> career information bank.

Every fact stored here is taken from the user's own documents (or typed by the
user). The optional AI pass is only used to *structure* text that the rule-based
parser could not; anything it returns must be found in the source text or it is
discarded, so it cannot invent experience."""
from __future__ import annotations

import logging
import re
import uuid

from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import Document, Profile, ProfileItem, ResumeTemplate, Skill, StoredFile
from ..activity import log_activity
from ..llm.client import LLMUnavailable, chat_json
from ..llm.client import is_available as llm_available
from ..parsing.extract import extract_any
from ..parsing.resume_parser import parse_certificate, parse_generic, parse_resume, parse_transcript
from ..resume.template import normalize_newlines, parse_template, template_items, template_skills
from ..skills.extract import canonical, skill_def
from ..storage import read_file

log = logging.getLogger("venator.import")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def get_profile(db: Session, user_id: int) -> Profile:
    p = db.get(Profile, user_id)
    if p is None:
        p = Profile(user_id=user_id, facts={})
        db.add(p)
        db.flush()
    return p


# ---------------------------------------------------------------------------
# Merging
# ---------------------------------------------------------------------------
def _same_item(a: ProfileItem, b: dict) -> bool:
    if a.kind != b.get("kind") and not ({a.kind, b.get("kind")} <= {"experience", "internship"}):
        return False
    ta, tb = _norm(a.title), _norm(b.get("title", ""))
    oa, ob = _norm(a.organization), _norm(b.get("organization", ""))
    if not ta and not tb:
        return False
    if a.kind in ("project", "certification", "achievement", "leadership", "coursework", "other", "publication"):
        return fuzz.token_set_ratio(ta, tb) >= 90 and (not oa or not ob or fuzz.token_set_ratio(oa, ob) >= 80)
    return fuzz.token_set_ratio(ta, tb) >= 85 and (fuzz.token_set_ratio(oa, ob) >= 85 if (oa and ob) else True)


def merge_items(db: Session, user_id: int, items: list[dict], source_doc_id: int | None) -> tuple[int, int]:
    existing = db.scalars(select(ProfileItem).where(ProfileItem.user_id == user_id)).all()
    next_order = (max((e.sort_order for e in existing), default=-1) + 1)
    added = updated = 0
    for raw in items:
        raw = dict(raw)
        raw.pop("_section", None)
        match = next((e for e in existing if _same_item(e, raw)), None)
        bullets = [dict(b, id=b.get("id") or uuid.uuid4().hex[:8]) for b in raw.get("bullets") or [] if (b.get("text") or "").strip()]
        if match:
            changed = False
            for f in ("organization", "location", "start_date", "end_date", "dates_text", "url", "section"):
                if raw.get(f) and not getattr(match, f):
                    setattr(match, f, raw[f])
                    changed = True
            if raw.get("tech"):
                merged = list(dict.fromkeys(list(match.tech or []) + list(raw["tech"])))
                if merged != list(match.tech or []):
                    match.tech = merged
                    changed = True
            if raw.get("details"):
                d = dict(match.details or {})
                for k, v in raw["details"].items():
                    if v not in (None, "", []) and not d.get(k):
                        d[k] = v
                        changed = True
                match.details = d
            if raw.get("template_ref") and not match.template_ref:
                # the LaTeX source is the exact original: adopt its heading values
                match.template_ref = raw["template_ref"]
                for f in ("title", "organization", "location", "dates_text", "url", "section"):
                    if raw.get(f):
                        setattr(match, f, raw[f])
                if raw.get("tech"):
                    match.tech = list(raw["tech"])
                changed = True
            cur = [dict(c) for c in match.bullets or []]
            for b in bullets:
                hit = next((c for c in cur if fuzz.ratio(_norm(c.get("text", "")), _norm(b["text"])) >= 92), None)
                if hit is None:
                    cur.append(b)
                    changed = True
                elif b.get("latex") and not hit.get("latex"):
                    hit.update({"text": b["text"], "latex": b["latex"], "orig_text": b.get("orig_text"), "lead": b.get("lead")})
                    changed = True
            if changed:
                match.bullets = cur
                updated += 1
            continue
        it = ProfileItem(
            user_id=user_id, kind=raw.get("kind", "other"), title=(raw.get("title") or "")[:300],
            organization=(raw.get("organization") or "")[:300], location=(raw.get("location") or "")[:200],
            start_date=raw.get("start_date") or "", end_date=raw.get("end_date") or "", dates_text=(raw.get("dates_text") or "")[:120],
            url=(raw.get("url") or "")[:500], tech=list(raw.get("tech") or []), details=raw.get("details") or {}, bullets=bullets,
            section=raw.get("section") or "", template_ref=raw.get("template_ref") or {}, source_doc_id=source_doc_id,
            verified=raw.get("verified", True), include=raw.get("include", "auto"), sort_order=next_order + int(raw.get("sort_order", 0)),
        )
        db.add(it)
        existing.append(it)
        added += 1
    db.flush()
    return added, updated


def merge_skills(db: Session, user_id: int, skills: list[dict], source: str) -> int:
    have = {s.canonical: s for s in db.scalars(select(Skill).where(Skill.user_id == user_id)).all()}
    n = 0
    base = (db.scalar(select(func.max(Skill.sort_order)).where(Skill.user_id == user_id)) or 0) + 1
    for i, s in enumerate(skills):
        name = (s.get("name") or "").strip()
        if not name or len(name) > 60:
            continue
        can = canonical(name)
        if can in have:
            ex = have[can]
            if s.get("group") and not ex.group:
                ex.group = s["group"]
            continue
        d = skill_def(name)
        sk = Skill(user_id=user_id, name=name, canonical=can, category=d.category, group=s.get("group") or "", source=source, sort_order=base + int(s.get("sort_order", i)))
        db.add(sk)
        have[can] = sk
        n += 1
    db.flush()
    return n


def merge_profile(p: Profile, fields: dict, overwrite: bool = False) -> list[str]:
    changed = []
    mapping = {"name": "full_name", "full_name": "full_name", "email": "email", "phone": "phone", "location": "location",
               "linkedin": "linkedin", "github": "github", "portfolio": "portfolio", "summary": "summary", "headline": "headline"}
    for k, attr in mapping.items():
        v = (fields.get(k) or "").strip() if isinstance(fields.get(k), str) else ""
        if v and (overwrite or not getattr(p, attr)):
            if getattr(p, attr) != v:
                setattr(p, attr, v[:2000])
                changed.append(attr)
    return changed


# ---------------------------------------------------------------------------
# Optional AI structuring (validated against the source text)
# ---------------------------------------------------------------------------
AI_PARSE_PROMPT = """Extract the resume below into JSON. Copy text exactly as written; do not summarise, invent or improve.
Schema: {"items":[{"kind":"education|experience|internship|project|certification|achievement|leadership|publication|other",
"title":"role / degree / project / certificate name","organization":"company / institution / issuer","location":"",
"dates_text":"as written","tech":["..."],"bullets":["exact bullet text"],"details":{"cgpa":"","degree":"","branch":"","grad_year":""}}],
"skills":[{"name":"","group":"skill line heading as written"}]}"""


def _in_source(text: str, src_norm: str) -> bool:
    t = _norm(text)
    if not t:
        return False
    if t in src_norm:
        return True
    return fuzz.partial_ratio(t, src_norm) >= 88


def ai_structure_resume(text: str) -> dict | None:
    if not llm_available():
        return None
    try:
        data = chat_json([{"role": "system", "content": AI_PARSE_PROMPT}, {"role": "user", "content": text[:14000]}], purpose="resume_parse", max_tokens=4000, temperature=0)
    except (LLMUnavailable, ValueError) as e:
        log.info("AI parse unavailable: %s", e)
        return None
    if not isinstance(data, dict):
        return None
    src = _norm(text)
    items, dropped = [], 0
    for it in data.get("items") or []:
        if not isinstance(it, dict) or not _in_source(it.get("title", ""), src):
            dropped += 1
            continue
        bl = [b for b in it.get("bullets") or [] if isinstance(b, str) and _in_source(b, src)]
        dropped += len(it.get("bullets") or []) - len(bl)
        items.append({
            "kind": it.get("kind") or "other", "title": it.get("title", ""),
            "organization": it.get("organization", "") if _in_source(it.get("organization", ""), src) else "",
            "location": it.get("location", "") if _in_source(it.get("location", ""), src) else "",
            "dates_text": it.get("dates_text", "") if _in_source(it.get("dates_text", ""), src) else "",
            "tech": [t for t in it.get("tech") or [] if isinstance(t, str) and _in_source(t, src)],
            "bullets": [{"text": b} for b in bl],
            "details": {k: v for k, v in (it.get("details") or {}).items() if v and _in_source(str(v), src)},
        })
    skills = [s for s in data.get("skills") or [] if isinstance(s, dict) and _in_source(s.get("name", ""), src)]
    return {"items": items, "skills": skills, "dropped": dropped}


# ---------------------------------------------------------------------------
# Document processing
# ---------------------------------------------------------------------------
def import_latex(db: Session, user_id: int, tex: str, name: str, doc_id: int | None, make_default: bool = True) -> dict:
    tex = normalize_newlines(tex)
    st = parse_template(tex)
    tpl = ResumeTemplate(user_id=user_id, name=name[:200] or "My template", tex_source=tex, structure=st, source_doc_id=doc_id)
    if make_default:
        for t in db.scalars(select(ResumeTemplate).where(ResumeTemplate.user_id == user_id)).all():
            t.is_default = False
        tpl.is_default = True
    db.add(tpl)
    db.flush()
    prof = get_profile(db, user_id)
    hf = st["header"].get("fields") or {}
    changed = merge_profile(prof, hf)
    added, updated = merge_items(db, user_id, template_items(st), doc_id)
    sk = merge_skills(db, user_id, template_skills(st), "latex")
    return {"template_id": tpl.id, "items_added": added, "items_updated": updated, "skills_added": sk, "profile_fields": changed,
            "sections": [{"title": s["title"], "kind": s["kind"], "mode": s["mode"]} for s in st["sections"]], "warnings": st.get("warnings", [])}


def _education_facts(db: Session, user_id: int, tr: dict) -> list[str]:
    prof = get_profile(db, user_id)
    facts = dict(prof.facts or {})
    notes = []
    if tr.get("cgpa"):
        facts["cgpa"] = tr["cgpa"]
        facts["cgpa_scale"] = tr.get("cgpa_scale") or 10.0
        notes.append(f"CGPA {tr['cgpa']}/{int(tr.get('cgpa_scale') or 10)}")
    if tr.get("active_backlogs") is not None:
        facts["active_backlogs"] = tr["active_backlogs"]
        notes.append(f"active backlogs: {tr['active_backlogs']}")
    if tr.get("courses"):
        facts["courses"] = [c["name"] for c in tr["courses"]][:80]
    prof.facts = facts
    # also attach CGPA to the main (latest) education item if it has none
    edu = db.scalars(select(ProfileItem).where(ProfileItem.user_id == user_id, ProfileItem.kind == "education").order_by(ProfileItem.sort_order)).first()
    if edu and tr.get("cgpa") and not (edu.details or {}).get("cgpa"):
        edu.details = {**(edu.details or {}), "cgpa": tr["cgpa"], "cgpa_scale": tr.get("cgpa_scale") or 10.0}
    return notes


def process_document(db: Session, doc: Document, use_ai: bool = True) -> dict:
    sf = db.get(StoredFile, doc.file_id) if doc.file_id else None
    data = read_file(sf) if sf else b""
    result: dict = {"warnings": []}
    try:
        name = (doc.filename or "").lower()
        if doc.kind == "resume_latex" or name.endswith(".tex"):
            tex = data.decode("utf-8", errors="replace")
            doc.kind = "resume_latex"
            doc.extracted_text = tex[:200000]
            result.update(import_latex(db, doc.user_id, tex, doc.title or doc.filename, doc.id))
        else:
            ex = extract_any(doc.filename, doc.mime, data)
            doc.extracted_text = ex.text[:200000]
            if not ex.text.strip():
                raise ValueError("No text could be extracted (scanned image without OCR?). Install tesseract or upload a text-based PDF/DOCX.")
            if doc.kind == "resume":
                parsed = parse_resume(ex)
                weak = len(parsed["items"]) < 2
                if weak and use_ai:
                    ai = ai_structure_resume(ex.text)
                    if ai and ai["items"]:
                        parsed["items"], parsed["skills"] = ai["items"], ai["skills"] or parsed["skills"]
                        result["warnings"].append(f"Structured with AI assistance; {ai['dropped']} fragment(s) not found in your file were discarded.")
                prof = get_profile(db, doc.user_id)
                is_first = not db.scalar(select(func.count()).select_from(ProfileItem).where(ProfileItem.user_id == doc.user_id))
                result["profile_fields"] = merge_profile(prof, parsed["profile"], overwrite=False)
                if is_first and parsed["profile"].get("location"):
                    prof.location = prof.location or parsed["profile"]["location"]
                result["items_added"], result["items_updated"] = merge_items(db, doc.user_id, parsed["items"], doc.id)
                result["skills_added"] = merge_skills(db, doc.user_id, parsed["skills"], "resume")
                result["mentioned_skills"] = parsed.get("mentioned_skills", [])[:40]
                result["warnings"] += parsed.get("warnings", [])
            elif doc.kind == "transcript":
                tr = parse_transcript(ex.text)
                result["transcript"] = {k: tr[k] for k in ("cgpa", "cgpa_scale", "active_backlogs", "degree", "branch")}
                result["courses"] = len(tr["courses"])
                result["notes"] = _education_facts(db, doc.user_id, tr)
                result["skills_suggested"] = tr["skills"]
            elif doc.kind == "certificate":
                item = parse_certificate(ex.text, doc.filename)
                item["details"]["document_id"] = doc.id
                result["items_added"], result["items_updated"] = merge_items(db, doc.user_id, [item], doc.id)
                result["item"] = {"title": item["title"], "issuer": item["organization"], "date": item["dates_text"]}
            elif doc.kind in ("internship", "project", "other"):
                item = parse_generic(ex.text, doc.kind, doc.filename)
                # supporting documents are suggestions: user confirms before they are used in resumes
                item["verified"] = doc.kind != "other"
                result["items_added"], result["items_updated"] = merge_items(db, doc.user_id, [item], doc.id)
                result["item"] = {"title": item["title"], "bullets": len(item["bullets"])}
        doc.parse_status = "parsed"
        doc.parse_result = result
        doc.parse_error = ""
        db.commit()
        log_activity("profile", "document_parsed", f"Parsed {doc.kind} '{doc.filename}': {result.get('items_added', 0)} new item(s), {result.get('skills_added', 0)} new skill(s)", user_id=doc.user_id, data={"document_id": doc.id})
    except Exception as e:  # noqa: BLE001 – report any parse failure to the user
        db.rollback()
        doc = db.get(Document, doc.id)
        doc.parse_status = "failed"
        doc.parse_error = str(e)[:2000]
        db.commit()
        log_activity("profile", "document_failed", f"Could not parse '{doc.filename}': {e}", user_id=doc.user_id, level="error", data={"document_id": doc.id})
        result["error"] = str(e)
    return result
