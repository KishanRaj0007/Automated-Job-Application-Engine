"""Resume library: generate (master / per job), preview, download, history,
manual LaTeX edits (re-compiled), delete."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import get_current_user
from ..models import ResumeVersion, StoredFile, User, UserJob
from ..services.resume.compiler import compile_tex
from ..services.resume.tailor import generate_resume
from ..services.storage import delete_file, read_file, save_file
from .common import own, resume_out

router = APIRouter(prefix="/api/resumes", tags=["resumes"])


@router.get("")
def library(kind: str = "", user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(ResumeVersion).where(ResumeVersion.user_id == user.id)
    if kind:
        q = q.where(ResumeVersion.kind == kind)
    rows = db.scalars(q.order_by(ResumeVersion.id.desc()).limit(500)).all()
    ujs = {uj.id: uj for uj in db.scalars(select(UserJob).where(UserJob.user_id == user.id, UserJob.id.in_([r.user_job_id for r in rows if r.user_job_id] or [0]))).all()}
    used = {uj.resume_version_id for uj in ujs.values() if uj.applied_at}
    out = []
    for r in rows:
        d = resume_out(r)
        uj = ujs.get(r.user_job_id)
        d["job"] = {"title": uj.job.title, "company": uj.job.company_name, "status": uj.status} if uj else None
        d["used_for_application"] = r.id in used
        out.append(d)
    return out


class GenIn(BaseModel):
    user_job_id: int | None = None
    use_ai: bool = True
    template_id: int | None = None
    label: str = ""


@router.post("/generate")
def generate(body: GenIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    job = uj = None
    if body.user_job_id:
        uj = own(db, UserJob, body.user_job_id, user.id)
        job = uj.job
    rv = generate_resume(db, user.id, job=job, user_job_id=uj.id if uj else None, use_ai=body.use_ai, template_id=body.template_id,
                         label=body.label, kind="tailored" if job else "master")
    if uj and rv.status == "ok" and not uj.applied_at:
        uj.resume_version_id = rv.id
        db.commit()
    return resume_out(rv, full=True)


@router.get("/{rid}")
def get_one(rid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = own(db, ResumeVersion, rid, user.id)
    d = resume_out(r, full=True)
    hist = []
    cur = r
    seen = set()
    while cur and cur.parent_id and cur.parent_id not in seen:
        seen.add(cur.parent_id)
        cur = db.get(ResumeVersion, cur.parent_id)
        if cur and cur.user_id == user.id:
            hist.append(resume_out(cur))
    d["history"] = hist
    if r.user_job_id:
        siblings = db.scalars(select(ResumeVersion).where(ResumeVersion.user_id == user.id, ResumeVersion.user_job_id == r.user_job_id).order_by(ResumeVersion.id.desc())).all()
        d["versions"] = [resume_out(x) for x in siblings]
    return d


@router.get("/{rid}/pdf")
def pdf(rid: int, download: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = own(db, ResumeVersion, rid, user.id)
    sf = db.get(StoredFile, r.pdf_file_id) if r.pdf_file_id else None
    if not sf:
        raise HTTPException(404, "No PDF for this version")
    disp = "attachment" if download else "inline"
    return Response(read_file(sf), media_type="application/pdf", headers={"Content-Disposition": f'{disp}; filename="{sf.filename}"', "Cache-Control": "private, max-age=3600"})


@router.get("/{rid}/tex")
def tex(rid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = own(db, ResumeVersion, rid, user.id)
    return Response(r.tex_source, media_type="application/x-tex", headers={"Content-Disposition": f'attachment; filename="resume_{rid}.tex"'})


class EditIn(BaseModel):
    tex_source: str = Field(min_length=50, max_length=400000)
    label: str = ""


@router.post("/{rid}/edit")
def edit(rid: int, body: EditIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Save a hand-edited LaTeX version (new version in the same history chain)."""
    r = own(db, ResumeVersion, rid, user.id)
    res = compile_tex(body.tex_source)
    if not res.ok:
        raise HTTPException(400, f"LaTeX error: {res.error}\n{res.log_excerpt}"[:3000])
    sf = save_file(db, user.id, f"resume_{r.id}_edited.pdf", res.pdf, "application/pdf")
    nv = ResumeVersion(user_id=user.id, user_job_id=r.user_job_id, job_id=r.job_id, template_id=r.template_id, parent_id=r.id, label=body.label or f"{r.label} (edited)",
                       kind="manual", tex_source=body.tex_source, pdf_file_id=sf.id, pages=res.pages, selection=r.selection, rewrites=[], keywords=r.keywords, method="manual", status="ok")
    db.add(nv)
    db.commit()
    if r.user_job_id:
        uj = db.get(UserJob, r.user_job_id)
        if uj and uj.user_id == user.id and not uj.applied_at:
            uj.resume_version_id = nv.id
            db.commit()
    return resume_out(nv, full=True)


@router.post("/{rid}/use")
def use_for_job(rid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = own(db, ResumeVersion, rid, user.id)
    if not r.user_job_id:
        raise HTTPException(400, "This version is not linked to a job")
    uj = own(db, UserJob, r.user_job_id, user.id)
    if uj.applied_at:
        raise HTTPException(400, "Already applied with another version")
    uj.resume_version_id = r.id
    db.commit()
    return {"ok": True}


@router.delete("/{rid}")
def delete(rid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = own(db, ResumeVersion, rid, user.id)
    uj = db.scalar(select(UserJob).where(UserJob.resume_version_id == r.id, UserJob.applied_at.is_not(None)))
    if uj:
        raise HTTPException(400, "This version was used for an application and is kept for your records.")
    sf = db.get(StoredFile, r.pdf_file_id) if r.pdf_file_id else None
    for u in db.scalars(select(UserJob).where(UserJob.resume_version_id == r.id)).all():
        u.resume_version_id = None
    db.delete(r)
    delete_file(db, sf)
    db.commit()
    return {"ok": True}


class PreviewIn(BaseModel):
    tex_source: str = Field(min_length=50, max_length=400000)


@router.post("/compile-preview")
def compile_preview(body: PreviewIn, user: User = Depends(get_current_user)):
    res = compile_tex(body.tex_source)
    if not res.ok:
        raise HTTPException(400, f"{res.error}\n{res.log_excerpt}"[:3000])
    return Response(res.pdf, media_type="application/pdf")
