"""Privacy: one user can never read or change another user's data, by id or through lists."""
from datetime import timedelta

from app.db import utcnow
from app.models import ApplicationAttempt, CalendarEvent, EmailMessage, Job, ResumeVersion, UserJob


def _seed_private_data(db, client, user_id: int) -> dict:
    """User A's records: some through the API, the rest straight into the DB."""
    item = client.post("/api/profile/items", json={"kind": "project", "title": "Secret Project", "bullets": [{"text": "Private bullet"}]}).json()
    doc = client.post("/api/profile/documents", data={"kind": "other", "title": "Private notes"},
                      files={"file": ("notes.txt", b"My private transcript text", "text/plain")}).json()
    job = Job(fingerprint=f"iso-{user_id}", title="Isolation Engineer", company_name="Private Co", first_seen_at=utcnow(), last_seen_at=utcnow())
    db.add(job)
    db.flush()
    uj = UserJob(user_id=user_id, job_id=job.id, status="applied", score=80, applied_at=utcnow())
    db.add(uj)
    db.flush()
    rv = ResumeVersion(user_id=user_id, user_job_id=uj.id, job_id=job.id, label="A's resume", kind="tailored", tex_source="\\documentclass{article}")
    em = EmailMessage(user_id=user_id, provider_id=f"iso-{user_id}", subject="Interview invite for A", category="interview", received_at=utcnow())
    ev = CalendarEvent(user_id=user_id, title="A's interview", start_at=utcnow() + timedelta(days=2))
    att = ApplicationAttempt(user_id=user_id, user_job_id=uj.id, mode="review", status="waiting_input")
    db.add_all([rv, em, ev, att])
    db.commit()
    return {"item": item["id"], "doc": doc["id"], "uj": uj.id, "rv": rv.id, "email": em.id, "event": ev.id, "attempt": att.id}


def test_users_cannot_see_or_touch_each_others_data(db, make_user):
    a_client, a = make_user()
    b_client, _ = make_user()
    ids = _seed_private_data(db, a_client, a["id"])

    # the owner can read their own records
    assert a_client.get(f"/api/jobs/{ids['uj']}").status_code == 200
    assert a_client.get(f"/api/resumes/{ids['rv']}").status_code == 200
    assert a_client.get(f"/api/emails/{ids['email']}").status_code == 200

    # …the other user gets "not found" for every one of them
    for path in (f"/api/jobs/{ids['uj']}", f"/api/resumes/{ids['rv']}", f"/api/resumes/{ids['rv']}/tex", f"/api/resumes/{ids['rv']}/pdf",
                 f"/api/emails/{ids['email']}", f"/api/applications/{ids['attempt']}", f"/api/applications/{ids['attempt']}/screenshot",
                 f"/api/profile/documents/{ids['doc']}/file"):
        assert b_client.get(path).status_code == 404, path
    assert b_client.patch(f"/api/jobs/{ids['uj']}", json={"status": "archived"}).status_code == 404
    assert b_client.put(f"/api/profile/items/{ids['item']}", json={"kind": "project", "title": "hacked"}).status_code == 404
    assert b_client.delete(f"/api/resumes/{ids['rv']}").status_code == 404
    assert b_client.delete(f"/api/calendar/{ids['event']}").status_code == 404
    assert b_client.patch(f"/api/emails/{ids['email']}", json={"category": "rejection"}).status_code == 404

    # …and none of A's records leak into B's lists
    blob = ""
    for p in ("/api/jobs?view=all&include_hidden=true", "/api/resumes", "/api/emails", "/api/calendar", "/api/profile", "/api/profile/documents",
              "/api/applications", "/api/tracker", "/api/history", "/api/notifications", "/api/actions"):
        r = b_client.get(p)
        assert r.status_code == 200, p
        blob += r.text
    for secret in ("Secret Project", "Private notes", "Isolation Engineer", "A's resume", "Interview invite for A", "A's interview"):
        assert secret not in blob, secret

    # nothing was changed by B's attempts
    db.expire_all()
    assert db.get(UserJob, ids["uj"]).status == "applied"
    assert db.get(ResumeVersion, ids["rv"]) is not None
