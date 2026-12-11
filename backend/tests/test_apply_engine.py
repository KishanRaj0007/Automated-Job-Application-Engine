"""Auto-apply end to end against a LOCAL fixture form (tests/fixtures/apply_form) – never a real site.

Covers: dry run never submits; unknown questions and consent are handed to the user instead of being
guessed; once answered the application is filled, the tailored resume attached and submitted; the
answers are remembered; applying twice to the same job is prevented.
"""
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.db import utcnow
from app.models import ApplicationAttempt, AnswerBank, Job, Profile, ProfileItem, Skill, UserJob
from app.services.apply.browser import browser_available
from app.services.apply.engine import create_attempt, resume_attempt_with_answers, run_attempt
from app.services.resume.compiler import latex_available
from conftest import FIXTURES

pytestmark = [
    pytest.mark.skipif(not browser_available()[0], reason="Chromium/Playwright not available"),
    pytest.mark.skipif(not latex_available(), reason="pdflatex not installed (a tailored resume is attached)"),
]


class _Recorder(SimpleHTTPRequestHandler):
    submissions: list = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length", 0)))
        type(self).submissions.append(json.loads(body or b"{}"))
        self.send_response(204)
        self.end_headers()

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def form_server():
    _Recorder.submissions = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Recorder, directory=str(FIXTURES / "apply_form")))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", _Recorder.submissions
    srv.shutdown()


@pytest.fixture
def applicant(db, make_user):
    _, u = make_user()
    uid = u["id"]
    p = db.get(Profile, uid)
    p.full_name, p.email, p.phone, p.linkedin = "Priya Sharma", "priya@example.com", "+91-9876543210", "https://linkedin.com/in/priya"
    p.facts = {"graduation_year": 2026, "authorized_countries": ["India"], "needs_sponsorship": False, "degree": "B.Tech", "branch": "Mechanical Engineering"}
    db.add(ProfileItem(user_id=uid, kind="education", section="Education", title="B.Tech, Mechanical Engineering", organization="NIT Trichy",
                       dates_text="2022 – 2026", details={"grad_year": 2026}))
    db.add(ProfileItem(user_id=uid, kind="project", section="Projects", title="Inventory API", tech=["Java", "Spring Boot"],
                       bullets=[{"text": "Built a REST API with Spring Boot and MySQL serving 3 warehouse apps"}]))
    db.add(Skill(user_id=uid, name="Java", canonical="java", group="Languages"))
    db.commit()
    return uid


def _job(db, uid, url, tag):
    job = Job(fingerprint=f"fixture-{tag}", title="Backend Engineer", company_name=f"Fixture Labs {tag}", location="Bengaluru, India", country="India",
              job_type="full_time", description="Java Spring Boot backend engineer. REST APIs, SQL.", apply_url=url,
              first_seen_at=utcnow(), last_seen_at=utcnow(), posted_at=utcnow())
    db.add(job)
    db.flush()
    uj = UserJob(user_id=uid, job_id=job.id, status="shortlisted", score=75, eligibility="eligible", recommendation="apply")
    db.add(uj)
    db.commit()
    return uj


def _run(db, uid, uj, mode):
    att = create_attempt(db, uid, uj, mode)
    db.commit()
    run_attempt(att.id)
    db.expire_all()
    return db.get(ApplicationAttempt, att.id)


def test_dry_run_fills_but_never_submits(db, applicant, form_server):
    base, submissions = form_server
    before = len(submissions)
    uj = _job(db, applicant, f"{base}/index.html?dry", "dry")
    att = _run(db, applicant, uj, "dry_run")
    # the unusual question still needs the user, so a dry run stops there – either way nothing is sent
    assert att.status in ("dry_run_ok", "waiting_input"), (att.status, att.error)
    assert len(submissions) == before
    assert db.get(UserJob, uj.id).applied_at is None


def test_full_application_flow(db, applicant, form_server):
    base, submissions = form_server
    uj = _job(db, applicant, f"{base}/index.html", "auto")

    # 1) standard fields are filled from the profile; the open question and the consent box go to the user
    att = _run(db, applicant, uj, "auto")
    assert att.status == "waiting_input", (att.status, att.error, att.log[-5:] if att.log else None)
    pending = {q["label"]: q["kind"] for q in att.needs["questions"]}
    fav = next(label for label in pending if "favourite open-source" in label.lower())
    assert any(kind == "consent" for kind in pending.values())
    assert not any(s.get("email") == "priya@example.com" for s in submissions)  # nothing sent yet

    # 2) the user answers once (and gives consent) -> the form is completed and submitted
    resume_attempt_with_answers(db, att, {fav: "PostgreSQL – I use it in two projects and admire its docs."}, consent=True)
    run_attempt(att.id)
    db.expire_all()
    att = db.get(ApplicationAttempt, att.id)
    assert att.status == "submitted", (att.status, att.error)
    sent = submissions[-1]
    assert sent["first_name"] == "Priya" and sent["last_name"] == "Sharma" and sent["email"] == "priya@example.com"
    assert sent["auth"] == "Yes" and sent["visa"] == "no" and sent["grad"] == "2026" and sent["consent"] == "on"
    assert sent["favourite"].startswith("PostgreSQL")
    assert sent["resume"].startswith("file:") and sent["resume"].endswith(tuple("0123456789"))  # a real PDF was attached

    uj = db.get(UserJob, uj.id)
    assert uj.applied_at is not None and uj.status == "applied" and uj.resume_version_id
    # 3) the answer is remembered for next time
    assert db.query(AnswerBank).filter(AnswerBank.user_id == applicant, AnswerBank.answer.like("PostgreSQL%")).count() == 1

    # 4) a second attempt at the same job is blocked
    again = _run(db, applicant, uj, "auto")
    assert again.status == "cancelled" and "Duplicate" in again.error
