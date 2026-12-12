"""Career profile: contact + facts, career-bank items, skills, documents,
resume templates and the application answer bank."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import AnswerBank, Document, Profile, ProfileItem, ResumeTemplate, Skill, StoredFile, User
from ..services.activity import log_activity
from ..services.apply.answers import norm_q
from ..services.profile.importer import get_profile, import_latex
from ..services.resume.template import SECTION_ACCEPTS, jakes_source, normalize_newlines, parse_template
from ..services.scheduler.queue import enqueue
from ..services.skills.extract import canonical, skill_def
from ..services.storage import delete_file, read_file, save_file
from .common import doc_out, item_out, iso, own, skill_out

router = APIRouter(prefix="/api/profile", tags=["profile"])

MAX_UPLOAD = 8 * 1024 * 1024
ITEM_KINDS = ["education", "experience", "internship", "project", "certification", "achievement", "leadership", "publication", "coursework", "other"]


def profile_out(p: Profile) -> dict:
    return {"full_name": p.full_name, "email": p.email, "phone": p.phone, "location": p.location, "linkedin": p.linkedin, "github": p.github,
            "portfolio": p.portfolio, "other_links": p.other_links or [], "headline": p.headline, "summary": p.summary, "facts": p.facts or {}, "updated_at": iso(p.updated_at)}


class ProfileIn(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None
    other_links: list | None = None
    headline: str | None = None
    summary: str | None = None
    facts: dict | None = None


@router.get("")
def get_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_profile(db, user.id)
    db.commit()
    items = db.scalars(select(ProfileItem).where(ProfileItem.user_id == user.id).order_by(ProfileItem.kind, ProfileItem.sort_order, ProfileItem.id)).all()
    skills = db.scalars(select(Skill).where(Skill.user_id == user.id).order_by(Skill.sort_order, Skill.id)).all()
    from ..services.matching.context import build_context

    ctx = build_context(db, user.id)
    derived = {"degree": ctx.degree, "branch": ctx.branch, "grad_year": ctx.grad_year, "cgpa": ctx.cgpa, "experience_years": round(ctx.experience_years, 2),
               "internship_months": ctx.internship_months, "active_backlogs": ctx.active_backlogs, "skills_total": len(ctx.skills)}
    return {"profile": profile_out(p), "items": [item_out(i) for i in items], "skills": [skill_out(s) for s in skills], "derived": derived, "kinds": ITEM_KINDS}


@router.patch("")
def update_profile(body: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_profile(db, user.id)
    data = body.model_dump(exclude_none=True)
    if "facts" in data:
        p.facts = {**(p.facts or {}), **data.pop("facts")}
    for k, v in data.items():
        setattr(p, k, v)
    db.commit()
    enqueue(db, "rematch", {}, user_id=user.id, priority=6, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return profile_out(p)


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------
class BulletIn(BaseModel):
    id: str | None = None
    text: str = Field(max_length=1000)
    hidden: bool = False


class ItemIn(BaseModel):
    kind: str
    title: str = Field(default="", max_length=300)
    organization: str = Field(default="", max_length=300)
    location: str = Field(default="", max_length=200)
    start_date: str = ""
    end_date: str = ""
    dates_text: str = ""
    url: str = ""
    tech: list[str] = []
    details: dict = {}
    bullets: list[BulletIn] = []
    include: str = "auto"
    section: str = ""
    verified: bool = True
    sort_order: int | None = None


def _apply_bullets(item: ProfileItem, bullets: list[BulletIn]) -> None:
    old = {b.get("id"): b for b in item.bullets or []}
    out = []
    for b in bullets:
        prev = old.get(b.id) if b.id else None
        nb = dict(prev) if prev else {"id": uuid.uuid4().hex[:8]}
        if prev and prev.get("text") != b.text:
            # edited: keep the original LaTeX only as provenance, render from the new text
            nb["orig_text"] = prev.get("orig_text", prev.get("text"))
        nb["text"] = b.text.strip()
        nb["hidden"] = b.hidden
        out.append(nb)
    item.bullets = out


@router.post("/items")
def create_item(body: ItemIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.kind not in ITEM_KINDS:
        raise HTTPException(400, "Unknown kind")
    order = body.sort_order if body.sort_order is not None else (db.scalar(select(func.max(ProfileItem.sort_order)).where(ProfileItem.user_id == user.id)) or 0) + 1
    it = ProfileItem(user_id=user.id, kind=body.kind, title=body.title, organization=body.organization, location=body.location, start_date=body.start_date,
                     end_date=body.end_date, dates_text=body.dates_text, url=body.url, tech=[t.strip() for t in body.tech if t.strip()], details=body.details,
                     include=body.include, section=body.section, verified=body.verified, sort_order=order, bullets=[])
    _apply_bullets(it, body.bullets)
    db.add(it)
    db.commit()
    enqueue(db, "rematch", {}, user_id=user.id, priority=6, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return item_out(it)


@router.put("/items/{iid}")
def update_item(iid: int, body: ItemIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    it = own(db, ProfileItem, iid, user.id)
    for f in ("kind", "title", "organization", "location", "start_date", "end_date", "dates_text", "url", "details", "include", "section", "verified"):
        setattr(it, f, getattr(body, f))
    it.tech = [t.strip() for t in body.tech if t.strip()]
    if body.sort_order is not None:
        it.sort_order = body.sort_order
    _apply_bullets(it, body.bullets)
    db.commit()
    enqueue(db, "rematch", {}, user_id=user.id, priority=6, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return item_out(it)


class OrderIn(BaseModel):
    ids: list[int]


@router.post("/items/reorder")
def reorder(body: OrderIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for n, iid in enumerate(body.ids):
        it = own(db, ProfileItem, iid, user.id)
        it.sort_order = n
    db.commit()
    return {"ok": True}


@router.delete("/items/{iid}")
def delete_item(iid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(own(db, ProfileItem, iid, user.id))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Skills
# ---------------------------------------------------------------------------
class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    group: str = ""
    proficiency: str = ""
    include: str = "auto"
    sort_order: int | None = None


class SkillsBulkIn(BaseModel):
    names: list[str]
    group: str = ""


@router.post("/skills")
def add_skill(body: SkillIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    can = canonical(body.name)
    ex = db.scalar(select(Skill).where(Skill.user_id == user.id, Skill.canonical == can))
    if ex:
        raise HTTPException(400, f"You already have '{ex.name}'")
    order = body.sort_order if body.sort_order is not None else (db.scalar(select(func.max(Skill.sort_order)).where(Skill.user_id == user.id)) or 0) + 1
    s = Skill(user_id=user.id, name=body.name.strip(), canonical=can, category=skill_def(body.name).category, group=body.group, proficiency=body.proficiency,
              include=body.include, source="manual", sort_order=order)
    db.add(s)
    db.commit()
    enqueue(db, "rematch", {}, user_id=user.id, priority=6, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return skill_out(s)


@router.post("/skills/bulk")
def add_skills(body: SkillsBulkIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.profile.importer import merge_skills

    n = merge_skills(db, user.id, [{"name": x, "group": body.group} for x in body.names], "manual")
    db.commit()
    enqueue(db, "rematch", {}, user_id=user.id, priority=6, dedupe_key=f"rematch:{user.id}")
    db.commit()
    return {"added": n}


@router.put("/skills/{sid}")
def update_skill(sid: int, body: SkillIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = own(db, Skill, sid, user.id)
    s.name, s.group, s.proficiency, s.include = body.name.strip(), body.group, body.proficiency, body.include
    s.canonical = canonical(s.name)
    if body.sort_order is not None:
        s.sort_order = body.sort_order
    db.commit()
    return skill_out(s)


@router.delete("/skills/{sid}")
def delete_skill(sid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(own(db, Skill, sid, user.id))
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
@router.get("/documents")
def list_docs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [doc_out(d) for d in db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.id.desc())).all()]


@router.post("/documents")
async def upload_doc(kind: str = Form(...), title: str = Form(""), file: UploadFile = File(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if kind not in ("resume", "resume_latex", "transcript", "certificate", "internship", "project", "other"):
        raise HTTPException(400, "Unknown document kind")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large (max 8 MB)")
    if not data:
        raise HTTPException(400, "Empty file")
    name = (file.filename or "document").replace("/", "_")[-200:]
    low = name.lower()
    if low.endswith(".tex"):
        kind = "resume_latex"
    if not low.endswith((".pdf", ".docx", ".tex", ".txt", ".png", ".jpg", ".jpeg", ".webp", ".md")):
        raise HTTPException(400, "Supported: PDF, DOCX, TEX, TXT, PNG/JPG")
    sf = save_file(db, user.id, name, data, file.content_type or "application/octet-stream")
    d = Document(user_id=user.id, kind=kind, title=title or name, file_id=sf.id, filename=name, mime=file.content_type or "", size=len(data), parse_status="pending")
    db.add(d)
    db.flush()
    enqueue(db, "document", {"document_id": d.id}, user_id=user.id, priority=1, dedupe_key=f"doc:{d.id}")
    db.commit()
    log_activity("profile", "uploaded", f"Uploaded {kind}: {name}", user_id=user.id)
    return doc_out(d)


@router.post("/documents/{did}/reparse")
def reparse(did: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = own(db, Document, did, user.id)
    d.parse_status = "pending"
    enqueue(db, "document", {"document_id": d.id}, user_id=user.id, priority=1, dedupe_key=f"doc:{d.id}")
    db.commit()
    return doc_out(d)


@router.get("/documents/{did}/file")
def doc_file(did: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = own(db, Document, did, user.id)
    sf = db.get(StoredFile, d.file_id) if d.file_id else None
    if not sf:
        raise HTTPException(404, "No file")
    return Response(read_file(sf), media_type=sf.mime or "application/octet-stream", headers={"Content-Disposition": f'inline; filename="{d.filename}"', "Cache-Control": "private, max-age=300"})


@router.delete("/documents/{did}")
def delete_doc(did: int, keep_items: bool = True, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = own(db, Document, did, user.id)
    if not keep_items:
        for it in db.scalars(select(ProfileItem).where(ProfileItem.user_id == user.id, ProfileItem.source_doc_id == d.id)).all():
            db.delete(it)
    sf = db.get(StoredFile, d.file_id) if d.file_id else None
    db.delete(d)
    delete_file(db, sf)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
def tpl_out(t: ResumeTemplate, full: bool = False) -> dict:
    st = t.structure or {}
    d = {"id": t.id, "name": t.name, "is_default": t.is_default, "target_pages": t.target_pages, "created_at": iso(t.created_at),
         "sections": [{"title": s["title"], "kind": s["kind"], "mode": s["mode"]} for s in st.get("sections", [])], "warnings": st.get("warnings", [])}
    if full:
        d["tex_source"] = t.tex_source
    return d


@router.get("/templates")
def list_templates(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ResumeTemplate).where(ResumeTemplate.user_id == user.id).order_by(ResumeTemplate.id.desc())).all()
    return {"templates": [tpl_out(t) for t in rows], "builtin": {"name": "Jake's Resume (built-in)", "is_default": not any(t.is_default for t in rows)}}


class TemplateIn(BaseModel):
    name: str = "My LaTeX template"
    tex: str = Field(min_length=50, max_length=400000)
    import_content: bool = True


@router.post("/templates")
def add_template(body: TemplateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        if body.import_content:
            r = import_latex(db, user.id, body.tex, body.name, None)
            db.commit()
            t = db.get(ResumeTemplate, r["template_id"])
            enqueue(db, "rematch", {}, user_id=user.id, priority=6, dedupe_key=f"rematch:{user.id}")
            db.commit()
            return {"template": tpl_out(t), "import": r}
        st = parse_template(body.tex)
    except ValueError as e:
        raise HTTPException(400, str(e))
    for t in db.scalars(select(ResumeTemplate).where(ResumeTemplate.user_id == user.id)).all():
        t.is_default = False
    t = ResumeTemplate(user_id=user.id, name=body.name, tex_source=normalize_newlines(body.tex), structure=st, is_default=True)
    db.add(t)
    db.commit()
    return {"template": tpl_out(t)}


class TemplatePatch(BaseModel):
    name: str | None = None
    is_default: bool | None = None
    target_pages: int | None = Field(default=None, ge=1, le=3)


@router.patch("/templates/{tid}")
def patch_template(tid: int, body: TemplatePatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    t = own(db, ResumeTemplate, tid, user.id)
    if body.name is not None:
        t.name = body.name
    if body.target_pages is not None:
        t.target_pages = body.target_pages
    if body.is_default is not None:
        for o in db.scalars(select(ResumeTemplate).where(ResumeTemplate.user_id == user.id)).all():
            o.is_default = False
        t.is_default = body.is_default
    db.commit()
    return tpl_out(t)


@router.post("/templates/use-builtin")
def use_builtin(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for o in db.scalars(select(ResumeTemplate).where(ResumeTemplate.user_id == user.id)).all():
        o.is_default = False
    db.commit()
    return {"ok": True}


@router.get("/templates/{tid}")
def get_template(tid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return tpl_out(own(db, ResumeTemplate, tid, user.id), full=True)


@router.delete("/templates/{tid}")
def delete_template(tid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(own(db, ResumeTemplate, tid, user.id))
    db.commit()
    return {"ok": True}


@router.get("/templates-builtin/source")
def builtin_source(user: User = Depends(get_current_user)):
    return Response(jakes_source(), media_type="text/plain")


@router.get("/sections")
def sections(user: User = Depends(get_current_user)):
    return {"accepts": SECTION_ACCEPTS}


# ---------------------------------------------------------------------------
# Answer bank
# ---------------------------------------------------------------------------
class AnswerIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    answer: str = Field(max_length=5000)
    approved: bool = True


def ans_out(a: AnswerBank) -> dict:
    return {"id": a.id, "question": a.question, "answer": a.answer, "source": a.source, "approved": a.approved, "uses": a.uses, "updated_at": iso(a.updated_at)}


@router.get("/answers")
def list_answers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [ans_out(a) for a in db.scalars(select(AnswerBank).where(AnswerBank.user_id == user.id).order_by(AnswerBank.updated_at.desc())).all()]


@router.post("/answers")
def add_answer(body: AnswerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from ..services.apply.answers import remember_answer

    a = remember_answer(db, user.id, body.question, body.answer, "user")
    a.approved = body.approved
    db.commit()
    return ans_out(a)


@router.put("/answers/{aid}")
def update_answer(aid: int, body: AnswerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = own(db, AnswerBank, aid, user.id)
    a.question, a.question_norm, a.answer, a.approved = body.question, norm_q(body.question), body.answer, body.approved
    db.commit()
    return ans_out(a)


@router.delete("/answers/{aid}")
def delete_answer(aid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.delete(own(db, AnswerBank, aid, user.id))
    db.commit()
    return {"ok": True}


@router.get("/application-facts")
def application_facts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """What the auto-filler will answer for standard questions (for review)."""
    from ..services.apply.answers import build_facts

    f = build_facts(db, user.id)
    return {"facts": f.values, "skills": f.skills}
