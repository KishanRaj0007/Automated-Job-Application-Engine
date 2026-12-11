"""Discovery de-duplication and parsing, and e-mail classification. No network: HTTP is faked."""
from datetime import datetime

import pytest
from sqlalchemy import func, select

from app.models import Job, JobSource
from app.services.discovery import feeds
from app.services.discovery.base import RawJob
from app.services.discovery.runner import upsert
from app.services.email.classifier import classify


def raw(source: str, sid: str, title="Backend Engineer", company="Dedupe Labs", location="Bengaluru, India", **kw) -> RawJob:
    return RawJob(source=source, source_job_id=sid, title=title, company=company, location=location,
                  description=kw.pop("description", "Java Spring Boot backend role. " * 5), apply_url=f"https://example.com/{source}/{sid}", **kw)


def test_same_job_on_two_boards_is_stored_once(db):
    a, new_a, _ = upsert(db, raw("greenhouse", "gh-1"), None)
    b, new_b, _ = upsert(db, raw("linkedin_alert", "li-9", title="Backend Engineer ", company="Dedupe Labs Pvt Ltd"), None)
    db.commit()
    assert new_a and not new_b and a.id == b.id
    assert db.scalar(select(func.count()).select_from(JobSource).where(JobSource.job_id == a.id)) == 2
    # seeing the same posting again is not "new"
    again, is_new, _ = upsert(db, raw("greenhouse", "gh-1"), None)
    assert again.id == a.id and not is_new


def test_different_city_is_a_different_job(db):
    a, *_ = upsert(db, raw("lever", "lv-1", company="Twin City Co", location="Pune, India"), None)
    b, *_ = upsert(db, raw("lever", "lv-2", company="Twin City Co", location="Hyderabad, India"), None)
    db.commit()
    assert a.id != b.id


def test_edited_title_is_followed_only_for_single_source_jobs(db):
    job, *_ = upsert(db, raw("ashby", "ab-1", title="Sofware Engneer", company="Typo Inc"), None)
    db.commit()
    job, _, changed = upsert(db, raw("ashby", "ab-1", title="Software Engineer", company="Typo Inc"), None)
    assert changed and job.title == "Software Engineer"
    upsert(db, raw("email_alerts", "em-1", title="Software Engineer", company="Typo Inc"), None)
    db.commit()
    job, _, _ = upsert(db, raw("ashby", "ab-1", title="Something Else Entirely", company="Typo Inc"), None)
    assert job.title == "Software Engineer"  # merged listing keeps its wording
    db.rollback()


class _Resp:
    def __init__(self, data):
        self._d, self.status_code = data, 200

    def json(self):
        return self._d

    def raise_for_status(self):
        pass


def test_hn_who_is_hiring_parser(monkeypatch):
    thread = {"children": [
        {"id": 1, "created_at": "2026-12-01T10:00:00Z", "text": "Acme Robotics | Senior Backend Engineer | Bengaluru, India | ONSITE | https://acme.example/jobs<p>We build warehouse robots. Java, Kafka, PostgreSQL. Apply at the link above."},
        {"id": 2, "created_at": "2026-12-01T11:00:00Z", "text": "https://zyaku.example/careers<p>ZYAKU is the company that does software engineering for a publishing platform built to keep working offline."},
        {"id": 3, "created_at": "2026-12-01T12:00:00Z", "text": "short"},
    ]}

    def fake_get(url, params=None, **kw):
        if "search_by_date" in url:
            return _Resp({"hits": [{"title": "Ask HN: Who is hiring? (December 2026)", "objectID": "999"}]})
        return _Resp(thread)

    monkeypatch.setattr(feeds, "get", fake_get)
    jobs = feeds.hn_hiring([], [], {})
    assert [(j.company, j.title) for j in jobs] == [("Acme Robotics", "Senior Backend Engineer")]
    assert jobs[0].location == "Bengaluru, India" and jobs[0].apply_url == "https://acme.example/jobs"


RCV = datetime(2026, 12, 10, 9, 0)


@pytest.mark.parametrize("subject,body,sender,category", [
    ("Thank you for applying to Acme", "We have received your application for Backend Engineer.", "Acme Careers <no-reply@greenhouse.io>", "confirmation"),
    ("Acme | Online assessment invitation", "Please complete the HackerRank coding assessment by 15 December 2026, 11:59 PM IST.", "Acme <recruiting@acme.com>", "assessment"),
    ("Interview scheduled – Backend Engineer", "Your technical interview is on 18 Dec 2026 at 3:00 PM IST on Google Meet.", "Talent <talent@acme.com>", "interview"),
    ("Update on your application", "Unfortunately, we have decided to move forward with other candidates.", "Acme <jobs@acme.com>", "rejection"),
    ("Offer letter – Acme", "We are delighted to offer you the position of Backend Engineer.", "HR <hr@acme.com>", "offer"),
    ("Documents required", "Please upload your marksheets and degree certificate to proceed.", "HR <hr@acme.com>", "doc_request"),
    ("Your weekly newsletter", "Top 10 tips for productivity this week.", "news@medium.com", "other"),
])
def test_email_categories(subject, body, sender, category):
    assert classify(subject, body, sender, RCV).category == category


def test_email_dates_and_links_are_extracted_in_utc():
    oa = classify("Acme | Online assessment", "Complete the assessment by 15 December 2026, 11:59 PM IST. https://hackerrank.com/test/abc", "Acme <r@acme.com>", RCV)
    assert oa.deadline == datetime(2026, 12, 15, 18, 29) and oa.assessment_links == ["https://hackerrank.com/test/abc"]
    iv = classify("Interview scheduled", "Interview on 18 Dec 2026 at 3:00 PM IST: https://meet.google.com/abc-defg-hij", "T <t@acme.com>", RCV)
    assert iv.when == datetime(2026, 12, 18, 9, 30) and iv.meeting_links == ["https://meet.google.com/abc-defg-hij"]
