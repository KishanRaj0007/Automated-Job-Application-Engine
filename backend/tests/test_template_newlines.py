"""LaTeX templates saved on Windows (CRLF line endings) parse and import exactly like LF ones."""
from sqlalchemy import select

from app.models import ProfileItem, ResumeTemplate
from app.services.resume.template import parse_template
from conftest import FIXTURES


def test_crlf_template_parses_like_lf():
    tex = (FIXTURES / "variant_resume.tex").read_text()
    lf = parse_template(tex)
    crlf = parse_template(tex.replace("\n", "\r\n"))
    assert crlf == lf
    assert "\r" not in repr(crlf)


def test_crlf_template_upload_is_stored_with_lf(db, make_user):
    c, u = make_user()
    tex = (FIXTURES / "variant_resume.tex").read_text().replace("\n", "\r\n")
    r = c.post("/api/profile/templates", json={"name": "Saved on Windows", "tex": tex})
    assert r.status_code == 200, r.text
    tpl = db.get(ResumeTemplate, r.json()["template"]["id"])
    assert "\r" not in tpl.tex_source
    items = db.scalars(select(ProfileItem).where(ProfileItem.user_id == u["id"])).all()
    fields = ("title", "organization", "location", "dates_text", "url", "tech", "details", "bullets", "section", "template_ref")
    assert items and not any("\r" in repr(getattr(i, f)) for i in items for f in fields)
