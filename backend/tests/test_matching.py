"""Matching rules from the brief: liberal branch rule, experience is a must, optimistic on missing skills."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.services.matching.context import UserContext
from app.services.matching.requirements import extract_requirements
from app.services.matching.scorer import score_job

CFG = {"roles": ["Java Backend"], "job_types": ["full_time", "internship"], "experience": {"min": 0, "max": 1}, "locations": ["India"]}


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def make_job(title: str, desc: str, **kw):
    req = extract_requirements(title, desc)
    d = dict(title=title, description=desc, requirements=req, company_name="Acme", country="India", deadline=None,
             experience_min=req.get("experience_min"), first_seen_at=_now(), posted_at=_now() - timedelta(days=1), job_type="full_time",
             location="Bengaluru, India", workplace="", salary_currency="", salary_max=None, salary_period="", salary_text="")
    d.update(kw)
    return SimpleNamespace(**d)


def student(branch: str = "Mechanical Engineering", **kw) -> UserContext:
    d = dict(user_id=1, skills={"java", "spring boot", "sql", "git", "rest api"}, declared_skills={"java", "spring boot", "sql"},
             degree="B.Tech", degree_level=2, branch=branch, grad_year=2026, cgpa=8.1, experience_years=0, location="Bengaluru")
    d.update(kw)
    return UserContext(**d)


@pytest.mark.parametrize("text,strict", [
    ("B.Tech/B.E. in Computer Science or related branches.", False),
    ("B.Tech in CSE/IT/ECE or any related discipline.", False),
    ("Degree in Computer Science or equivalent practical experience.", False),
    ("B.Tech in Computer Science. Experience with Java.", False),
    ("We use it only when needed. B.Tech any branch.", False),
    ("Eligibility: B.Tech in Computer Science Engineering (CSE) only. Other branches are not eligible.", True),
    ("Open only to B.Tech CSE/IT students of 2026 batch.", True),
    ("Only CSE and IT students can apply.", True),
    ("B.E./B.Tech in CSE, IT, ECE. Other branches are not eligible.", True),
    ("CSE/IT branches only.", True),
])
def test_branch_restriction_only_when_explicit(text, strict):
    assert extract_requirements("Software Engineer", text)["branch_strict"] is strict


@pytest.mark.parametrize("branch,wording,eligible", [
    ("Mechanical Engineering", "B.Tech in CSE or related branches.", True),
    ("Mechanical Engineering", "B.Tech in Computer Science Engineering (CSE) only. Other branches are not eligible.", False),
    ("Information Technology", "Open only to B.Tech CSE/IT students.", True),
    ("Information Technology", "B.Tech in Computer Science Engineering (CSE) only. Other branches are not eligible.", False),
    ("Computer Science and Engineering", "Open only to B.Tech CSE/IT students.", True),
])
def test_branch_eligibility(branch, wording, eligible):
    m = score_job(student(branch), make_job("Java Backend Developer", wording + " Java, Spring Boot."), CFG)
    assert (m.eligibility != "ineligible") is eligible, (m.eligibility, m.rejection_reasons)


def test_experience_requirement_is_a_must():
    m = score_job(student(), make_job("Senior Java Developer", "Requirements:\n- 3+ years of experience in Java\n- Spring Boot, Kafka"), CFG)
    assert m.eligibility == "ineligible"
    assert any("3+ years" in r for r in m.rejection_reasons)


def test_missing_skills_never_make_a_job_ineligible():
    desc = "Required skills:\n- Java\n- Spring Boot\n- Kafka\n- Kubernetes\n- AWS\n- Docker\n- Redis\nFreshers welcome."
    m = score_job(student(), make_job("Backend Engineer (Java)", desc), CFG)
    assert m.eligibility != "ineligible"
    assert m.recommendation in ("apply", "consider")
    assert {"Kafka", "Kubernetes"} <= set(m.missing_skills)
    assert {"Java", "Spring Boot"} <= set(m.matched_skills)


def test_good_fit_is_recommended():
    m = score_job(student(), make_job("Java Backend Developer", "B.Tech any branch. Java, Spring Boot, SQL, REST APIs. 2026 batch."), CFG)
    assert m.eligibility == "eligible" and m.recommendation == "apply"
    assert m.score >= 60


def test_graduation_year_mismatch_is_flagged():
    m = score_job(student(grad_year=2023), make_job("Java Backend Developer", "Eligible batch: 2026 graduates only. Java, Spring Boot."), CFG)
    assert m.eligibility in ("ineligible", "likely") and m.rejection_reasons + m.concerns


def test_newer_postings_rank_higher():
    ctx = student()
    fresh = score_job(ctx, make_job("Java Backend Developer", "Java, Spring Boot.", posted_at=_now() - timedelta(hours=3)), CFG)
    stale = score_job(ctx, make_job("Java Backend Developer", "Java, Spring Boot.", posted_at=_now() - timedelta(days=25),
                                    first_seen_at=_now() - timedelta(days=25)), CFG)
    assert fresh.rank > stale.rank


def test_deadline_soon_is_prioritised():
    cfg = dict(CFG, deadline_within_days=10)
    soon = score_job(student(), make_job("Java Backend Developer", "Java, Spring Boot.", deadline=_now() + timedelta(days=2)), cfg)
    later = score_job(student(), make_job("Java Backend Developer", "Java, Spring Boot.", deadline=_now() + timedelta(days=40)), cfg)
    assert soon.rank > later.rank
    assert any("Closes in" in s for s in soon.strengths)


def test_company_type_preference():
    ctx = student(company_types={"acme": "startup"})
    liked = score_job(ctx, make_job("Java Backend Developer", "Java, Spring Boot."), dict(CFG, company_types=["startup"]))
    other = score_job(ctx, make_job("Java Backend Developer", "Java, Spring Boot."), dict(CFG, company_types=["mnc"]))
    assert liked.score > other.score
