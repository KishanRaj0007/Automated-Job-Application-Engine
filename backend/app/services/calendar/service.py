"""Interview / assessment events: stored locally, pushed to Google Calendar when
connected (with early reminders so there is time to prepare), and always
available as a private ICS feed any calendar app can subscribe to."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db import utcnow
from ...models import AutomationSettings, CalendarEvent, User
from ..activity import log_activity
from ..email.google import SCOPE_CAL, GoogleError, api, google_account, has_scope

KIND_DURATION = {"interview": 60, "assessment": 90, "deadline": 30, "followup": 15, "prep": 60, "other": 30}
# Google reminders (minutes before): 2 days, 1 day, 2 hours, 30 min. Max 5 overrides.
REMINDERS = {
    "interview": [2880, 1440, 120, 30],
    "assessment": [2880, 1440, 180, 30],
    "deadline": [2880, 1440, 240],
    "prep": [60],
    "followup": [60],
    "other": [1440, 60],
}
KIND_COLOR = {"interview": "11", "assessment": "6", "deadline": "5", "prep": "9", "followup": "8", "other": "8"}  # Google colorIds


def _rfc(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat() + "Z"


def push_to_google(db: Session, ev: CalendarEvent) -> bool:
    a = db.get(AutomationSettings, ev.user_id)
    if a is not None and not a.calendar_enabled:
        return False
    acc = google_account(db, ev.user_id)
    if not has_scope(acc, SCOPE_CAL):
        return False
    end = ev.end_at or ev.start_at + timedelta(minutes=KIND_DURATION.get(ev.kind, 30))
    body = {
        "summary": ev.title, "description": ev.description[:7000], "location": ev.location[:900],
        "start": {"dateTime": _rfc(ev.start_at), "timeZone": "UTC"} if not ev.all_day else {"date": ev.start_at.date().isoformat()},
        "end": {"dateTime": _rfc(end), "timeZone": "UTC"} if not ev.all_day else {"date": (ev.start_at.date() + timedelta(days=1)).isoformat()},
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": m} for m in REMINDERS.get(ev.kind, [60])][:4] + [{"method": "email", "minutes": 1440}]},
        "colorId": KIND_COLOR.get(ev.kind, "8"),
        "source": {"title": "Venator", "url": "https://github.com"},
    }
    try:
        if ev.google_event_id:
            data = api(db, acc, "PATCH", f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{ev.google_event_id}", json=body)
        else:
            data = api(db, acc, "POST", "https://www.googleapis.com/calendar/v3/calendars/primary/events", json=body)
        ev.google_event_id = data.get("id", "")
        ev.google_link = data.get("htmlLink", "")
        ev.sync_status = "synced"
        ev.sync_error = ""
        db.commit()
        return True
    except GoogleError as e:
        ev.sync_status = "error"
        ev.sync_error = str(e)[:1000]
        db.commit()
        return False


def delete_from_google(db: Session, ev: CalendarEvent) -> None:
    if not ev.google_event_id:
        return
    acc = google_account(db, ev.user_id)
    if not acc:
        return
    try:
        api(db, acc, "DELETE", f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{ev.google_event_id}")
    except GoogleError:
        pass


def create_event(db: Session, user_id: int, kind: str, title: str, start: datetime, description: str = "", location: str = "",
                 user_job_id: int | None = None, email_id: int | None = None, end: datetime | None = None, all_day: bool = False, notify_user: bool = True) -> CalendarEvent:
    from ..notify.service import notify

    # de-duplicate: same job + kind + start within 30 min
    q = select(CalendarEvent).where(CalendarEvent.user_id == user_id, CalendarEvent.kind == kind,
                                    CalendarEvent.start_at.between(start - timedelta(minutes=30), start + timedelta(minutes=30)))
    if user_job_id:
        q = q.where(CalendarEvent.user_job_id == user_job_id)
    ex = db.scalar(q)
    if ex:
        return ex
    ev = CalendarEvent(user_id=user_id, kind=kind, title=title[:400], description=description, location=location[:600], start_at=start,
                       end_at=end, all_day=all_day, user_job_id=user_job_id, email_id=email_id)
    db.add(ev)
    db.commit()
    synced = push_to_google(db, ev)
    # a preparation block two days ahead for interviews/assessments
    if kind in ("interview", "assessment") and start - utcnow() > timedelta(days=2, hours=2):
        prep_start = start - timedelta(days=2)
        prep = CalendarEvent(user_id=user_id, kind="prep", title=f"Prepare: {title}"[:400], description="Preparation block created by Venator.\n\n" + description[:3000],
                             start_at=prep_start, end_at=prep_start + timedelta(hours=1), user_job_id=user_job_id, email_id=email_id)
        db.add(prep)
        db.commit()
        push_to_google(db, prep)
    log_activity("calendar", "event_created", f"Calendar: {title} on {start:%d %b %Y %H:%M} UTC{' (synced to Google)' if synced else ''}", user_id=user_id, data={"event_id": ev.id})
    if notify_user:
        u = db.get(User, user_id)
        local = _local(start, u)
        notify(db, user_id, "calendar", f"Added to calendar: {title}", f"{local}{' – synced to Google Calendar with reminders 2 days, 1 day and 2 hours before' if synced else ' – add the ICS feed or connect Google Calendar to get reminders'}",
               link="/calendar", severity="info")
    return ev


def _local(dt: datetime, user: User | None) -> str:
    from zoneinfo import ZoneInfo

    try:
        tz = ZoneInfo(user.timezone if user else "Asia/Kolkata")
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("Asia/Kolkata")
    return dt.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).strftime("%a %d %b %Y, %I:%M %p %Z")


def send_due_reminders(db: Session) -> int:
    """In-app/push reminders 24 h and 2 h before (independent of Google)."""
    from ..notify.service import notify

    now = utcnow()
    n = 0
    evs = db.scalars(select(CalendarEvent).where(CalendarEvent.start_at.between(now, now + timedelta(hours=49)), CalendarEvent.kind.in_(["interview", "assessment", "deadline"]))).all()
    for ev in evs:
        sent = list(ev.reminders_sent or [])
        delta = ev.start_at - now
        for key, window in (("48h", timedelta(hours=48)), ("24h", timedelta(hours=24)), ("2h", timedelta(hours=2))):
            if delta <= window and key not in sent:
                u = db.get(User, ev.user_id)
                notify(db, ev.user_id, "reminder", f"{'Soon' if key == '2h' else 'Upcoming'}: {ev.title}", f"{_local(ev.start_at, u)}{(' · ' + ev.location) if ev.location else ''}", link="/calendar", severity="warning" if key == "2h" else "info")
                sent.append(key)
                n += 1
                break
        ev.reminders_sent = sent
    db.commit()
    return n


def _ics_escape(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def ics_feed(db: Session, user_id: int) -> str:
    evs = db.scalars(select(CalendarEvent).where(CalendarEvent.user_id == user_id, CalendarEvent.start_at >= utcnow() - timedelta(days=60))).all()
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Venator//Job Hunt//EN", "CALSCALE:GREGORIAN", "X-WR-CALNAME:Venator – interviews & assessments", "X-PUBLISHED-TTL:PT1H"]
    stamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    for ev in evs:
        end = ev.end_at or ev.start_at + timedelta(minutes=KIND_DURATION.get(ev.kind, 30))
        lines += ["BEGIN:VEVENT", f"UID:venator-{ev.id}@venator", f"DTSTAMP:{stamp}"]
        if ev.all_day:
            lines += [f"DTSTART;VALUE=DATE:{ev.start_at:%Y%m%d}", f"DTEND;VALUE=DATE:{(ev.start_at + timedelta(days=1)):%Y%m%d}"]
        else:
            lines += [f"DTSTART:{ev.start_at:%Y%m%dT%H%M%SZ}", f"DTEND:{end:%Y%m%dT%H%M%SZ}"]
        lines += [f"SUMMARY:{_ics_escape(ev.title)}", f"DESCRIPTION:{_ics_escape(ev.description[:2000])}", f"LOCATION:{_ics_escape(ev.location)}"]
        for m in REMINDERS.get(ev.kind, [60])[:3]:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(ev.title)}", f"TRIGGER:-PT{m}M", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
