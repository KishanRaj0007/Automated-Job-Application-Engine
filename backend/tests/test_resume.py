"""Resume engine: the user's template is reproduced exactly, tailoring only picks and orders verified facts."""
import re

import pytest

from app.models import Job, Profile, ProfileItem, ResumeTemplate, Skill
from app.services.matching.requirements import extract_requirements
from app.services.resume.compiler import latex_available
from app.services.resume.latex import latex_to_text, match_brace, text_to_latex
from app.services.resume.tailor import generate_resume
from app.services.resume.template import parse_template, template_items, template_skills
from app.services.skills.extract import canonical
from conftest import FIXTURES

pytestmark = pytest.mark.skipif(not latex_available(), reason="pdflatex (TeX Live) is not installed")

EXTRA_PROJECTS = [
    ("KafkaFlow", ["Java", "Spring Boot", "Kafka", "PostgreSQL"], ["Built an event-driven order pipeline with Spring Boot and Kafka processing 5,000 events per minute",
                                                                 "Designed PostgreSQL schemas with partitioning that cut query latency by 40%"]),
    ("PixelArt", ["JavaScript", "HTML", "CSS"], ["Created a browser pixel editor with undo history and PNG export", "Implemented flood fill with an iterative scanline algorithm"]),
    ("StockSense", ["Python", "Pandas", "scikit-learn"], ["Trained a gradient-boosting model to classify price movement with 61% accuracy", "Built a feature pipeline over 10 years of NSE data"]),
    ("CacheLayer", ["Java", "Redis", "Spring Boot", "AWS"], ["Added a Redis read-through cache to a Spring Boot REST API, cutting p95 latency from 220 ms to 35 ms",
                                                           "Deployed on AWS EC2 behind an Application Load Balancer"]),
    ("CampusEvents", ["Flutter", "Firebase"], ["Shipped a Flutter app used by 1,200 students to discover campus events", "Integrated Firebase Cloud Messaging for reminders"]),
]


@pytest.fixture
def resume_user(db, make_user):
    _, u = make_user()
    tex = (FIXTURES / "variant_resume.tex").read_text()
    st = parse_template(tex)
    db.add(ResumeTemplate(user_id=u["id"], name="Uploaded", tex_source=tex, structure=st, is_default=True))
    # what importing the file does: contact details come from the template's own header
    hf = st["header"]["fields"]
    p = db.get(Profile, u["id"])
    p.full_name, p.email, p.phone, p.linkedin, p.github = hf["name"], hf["email"], hf["phone"], hf["linkedin"], hf["github"]
    for it in template_items(st):
        db.add(ProfileItem(user_id=u["id"], **it))
    for s in template_skills(st):
        db.add(Skill(user_id=u["id"], name=s["name"], canonical=canonical(s["name"]), group=s["group"], sort_order=s["sort_order"]))
    db.commit()
    return u["id"], tex


def resume_items(tex: str) -> list[str]:
    body, out, i = tex.split("\\begin{document}")[1], [], 0
    while (i := body.find("\\resumeItem{", i)) >= 0:
        start = i + len("\\resumeItem")
        end = match_brace(body, start)
        out.append(body[start + 1:end])
        i = end
    return out


def skill_names(tex: str) -> list[str]:
    sec = tex.split("\\section{Technical Skills}")[1].split("\\section")[0].split("\\end{itemize}")[0]
    names = []
    for line in re.findall(r"\\textbf\{[^}]*:\}\s*([^\n\\]+)", sec):
        names += [n.strip() for n in line.split(",") if n.strip()]
    return names


def _preamble(tex: str) -> str:
    return tex.split("\\begin{document}")[0]


def test_master_resume_reproduces_the_uploaded_template_exactly(db, resume_user):
    uid, tex = resume_user
    rv = generate_resume(db, uid, job=None, kind="master", use_ai=False)
    assert rv.status == "ok", rv.error
    assert rv.tex_source == tex
    assert rv.pages == 1


def test_tailoring_picks_relevant_projects_and_never_invents(db, resume_user):
    uid, tex = resume_user
    for i, (title, tech, bullets) in enumerate(EXTRA_PROJECTS):
        db.add(ProfileItem(user_id=uid, kind="project", section="Projects", title=title, tech=tech, dates_text="2024",
                           bullets=[{"text": b} for b in bullets], sort_order=50 + i))
    for s in ("Kafka", "Redis", "AWS", "PostgreSQL", "Pandas", "scikit-learn", "Flutter", "Firebase", "HTML", "CSS"):
        db.add(Skill(user_id=uid, name=s, canonical=canonical(s), sort_order=100))
    db.commit()
    desc = "We need a Java backend engineer: Spring Boot, REST APIs, PostgreSQL, Kafka, Docker. Nice to have: AWS, Redis."
    job = Job(fingerprint="resume-test", title="Backend Engineer", company_name="Acme", description=desc)
    job.requirements = extract_requirements(job.title, desc)
    db.add(job)
    db.commit()

    rv = generate_resume(db, uid, job=job, use_ai=False)
    assert rv.status == "ok", rv.error
    assert rv.pages == 1  # a bigger career bank is trimmed to fit, never spills onto page 2
    assert _preamble(rv.tex_source) == _preamble(tex)  # the template's look is untouched

    projects = [i["title"] for s in rv.selection["sections"] for i in s.get("items", []) if s["title"].lower().startswith("project")]
    assert "KafkaFlow" in projects and "CacheLayer" in projects
    for weak in ("PixelArt", "CampusEvents"):
        if weak in projects:
            assert projects.index(weak) > projects.index("KafkaFlow")

    # nothing that isn't in the career bank: every bullet in the PDF source is one of the user's own bullets,
    # and every listed skill is one the user has
    bank = db.query(ProfileItem).filter_by(user_id=uid).all()
    bank_bullets = {latex_to_text(text_to_latex(b["text"])) for it in bank for b in (it.bullets or [])}
    # one-line items (achievements, certifications) keep their original formatting in details["text"]
    bank_bullets |= {latex_to_text(text_to_latex((it.details or {}).get("text") or it.title)) for it in bank}
    items = resume_items(rv.tex_source)
    assert len(items) >= 5
    for item in items:
        assert latex_to_text(item) in bank_bullets, item
    bank_skills = {canonical(s.name) for s in db.query(Skill).filter_by(user_id=uid)}
    names = skill_names(rv.tex_source)
    assert "Java" in names and "Kafka" in names  # job-relevant skills are listed
    for name in names:
        assert canonical(name) in bank_skills, name


def test_jakes_template_is_the_default(db, make_user):
    _, u = make_user()
    p = db.get(Profile, u["id"])
    p.full_name, p.email = "Ravi Kumar", "ravi@example.com"
    db.add(ProfileItem(user_id=u["id"], kind="education", section="Education", title="B.Tech, Mechanical Engineering", organization="NIT Trichy",
                       dates_text="2022 – 2026", details={"cgpa": "8.1"}))
    db.add(ProfileItem(user_id=u["id"], kind="project", section="Projects", title="Inventory API", tech=["Java", "Spring Boot"],
                       bullets=[{"text": "Built a REST API with Spring Boot and MySQL serving 3 warehouse apps"}]))
    db.add(Skill(user_id=u["id"], name="Java", canonical="java", group="Languages"))
    db.commit()
    rv = generate_resume(db, u["id"], job=None, kind="master", use_ai=False)
    assert rv.status == "ok", rv.error
    assert "\\resumeSubheading" in rv.tex_source and "Inventory API" in rv.tex_source
    assert rv.pages == 1
