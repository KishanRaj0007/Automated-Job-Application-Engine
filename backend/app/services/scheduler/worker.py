"""Background worker: a scheduler tick (decides what is due) plus two lanes that
execute queued tasks – a general lane and a browser lane (applications), so a
long hunt never blocks applying and vice-versa.

Runs inside the web process (RUN_WORKER=true, default) or standalone with
`python -m app.worker` (e.g. on a home PC that has a residential IP)."""
from __future__ import annotations

import logging
import threading
import time
import traceback
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select

from ...config import settings
from ...db import SessionLocal, utcnow
from ...models import (
    ActivityLog, ApplicationAttempt, AutomationSettings, CalendarEvent, Document, IntegrationAccount, Job, JobProfile, LLMCache,
    Notification, StoredFile, Task, User, UserJob,
)
from ..activity import log_activity
from ..settings_store import get_setting
from . import queue as Q

log = logging.getLogger("venator.worker")

BROWSER_TYPES = ["apply"]
DEFAULT_SCHEDULE = {"mode": "daily", "weekdays": [0, 1, 2, 3, 4, 5, 6], "times": ["08:00", "19:00"], "interval_hours": 6, "every_n_days": 2, "anchor": ""}
EMAIL_EVERY_MIN = 20
APPLY_SPACING_S = 75  # polite gap between two submissions of the same user

_state = {"last_tick": None, "running": False, "lanes": {}, "started_at": None}


# ---------------------------------------------------------------------------
# Hunt schedule
# ---------------------------------------------------------------------------
def schedule_of(a: AutomationSettings | None) -> dict:
    s = dict(DEFAULT_SCHEDULE)
    s.update((a.schedule if a else {}) or {})
    return s


def is_hunt_day(s: dict, local: datetime) -> bool:
    mode = s.get("mode", "daily")
    if mode == "weekdays":
        return local.weekday() in set(int(x) for x in s.get("weekdays") or [])
    if mode == "alternate":
        n = max(2, int(s.get("every_n_days") or 2))
        try:
            anchor = datetime.fromisoformat(s.get("anchor")).date() if s.get("anchor") else datetime(2026, 1, 1).date()
        except ValueError:
            anchor = datetime(2026, 1, 1).date()
        return (local.date() - anchor).days % n == 0
    if mode == "off":
        return False
    return True  # daily / interval


def last_due_slot(s: dict, now_utc: datetime, tz: ZoneInfo) -> datetime | None:
    """Most recent scheduled slot (UTC) at or before now on a hunt day (looking back 2 days)."""
    local_now = now_utc.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    if s.get("mode") == "interval":
        return None
    for back in range(0, 3):
        day = (local_now - timedelta(days=back))
        if not is_hunt_day(s, day):
            continue
        slots = []
        for t in s.get("times") or ["08:00"]:
            try:
                hh, mm = [int(x) for x in str(t).split(":")[:2]]
            except ValueError:
                continue
            slot = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if slot <= local_now:
                slots.append(slot)
        if slots:
            return max(slots).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return None


def hunt_due(a: AutomationSettings, user: User, now: datetime) -> bool:
    if not a.discovery_enabled:
        return False
    s = schedule_of(a)
    try:
        tz = ZoneInfo(user.timezone or "Asia/Kolkata")
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("Asia/Kolkata")
    if s.get("mode") == "interval":
        local = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
        if not is_hunt_day({**s, "mode": "weekdays"} if s.get("weekdays") and len(s["weekdays"]) < 7 else s, local):
            return False
        hrs = max(2, int(s.get("interval_hours") or 6))
        return a.last_hunt_at is None or now - a.last_hunt_at >= timedelta(hours=hrs)
    slot = last_due_slot(s, now, tz)
    if slot is None:
        return False
    if now - slot > timedelta(hours=20):
        return False  # missed by a long way (host was asleep) – wait for the next slot
    return a.last_hunt_at is None or a.last_hunt_at < slot


def next_hunt_at(a: AutomationSettings, user: User) -> datetime | None:
    s = schedule_of(a)
    try:
        tz = ZoneInfo(user.timezone or "Asia/Kolkata")
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("Asia/Kolkata")
    now = utcnow()
    if not a.discovery_enabled or s.get("mode") == "off":
        return None
    if s.get("mode") == "interval":
        hrs = max(2, int(s.get("interval_hours") or 6))
        return (a.last_hunt_at + timedelta(hours=hrs)) if a.last_hunt_at else now
    local_now = now.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    for fwd in range(0, 15):
        day = local_now + timedelta(days=fwd)
        if not is_hunt_day(s, day):
            continue
        for t in sorted(s.get("times") or ["08:00"]):
            try:
                hh, mm = [int(x) for x in str(t).split(":")[:2]]
            except ValueError:
                continue
            slot = day.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if slot > local_now:
                return slot.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return None


# ---------------------------------------------------------------------------
# Task handlers
# ---------------------------------------------------------------------------
def h_hunt(t: Task) -> dict:
    from ..apply.engine import queue_auto_applications
    from ..discovery.runner import run_discovery_for_user

    stats = run_discovery_for_user(t.user_id, force=bool(t.payload.get("force")))
    with SessionLocal() as db:
        a = db.get(AutomationSettings, t.user_id)
        if a and a.resume_enabled:
            Q.enqueue(db, "prepare_resumes", {}, user_id=t.user_id, priority=5, dedupe_key=f"prep:{t.user_id}")
        if a and a.apply_enabled:
            stats["queued_applications"] = queue_auto_applications(db, t.user_id)
        db.commit()
        _digest(db, t.user_id, stats)
    return stats


def _digest(db, user_id: int, stats: dict) -> None:
    from ..notify.service import notify

    rec = stats.get("apply_recommended", 0)
    if not rec and not stats.get("queued_applications"):
        return
    notify(db, user_id, "digest", f"Hunt complete: {stats.get('new_matches', 0)} new matches, {rec} worth applying",
           f"{stats.get('new_jobs', 0)} new postings scanned · {stats.get('queued_applications', 0)} applications queued", link="/discover", severity="info")


def h_prepare_resumes(t: Task) -> dict:
    """Pre-generate tailored resumes for the top recommended jobs (so 'Apply' is instant)."""
    from ..resume.tailor import generate_resume

    n = 0
    with SessionLocal() as db:
        ujs = db.scalars(select(UserJob).where(UserJob.user_id == t.user_id, UserJob.recommendation == "apply", UserJob.resume_version_id.is_(None),
                                               UserJob.status.in_(["discovered", "shortlisted", "ready"]), UserJob.hidden.is_(False)).order_by(UserJob.rank_score.desc()).limit(int(t.payload.get("limit", 12)))).all()
        for uj in ujs:
            rv = generate_resume(db, t.user_id, job=uj.job, user_job_id=uj.id)
            if rv.status == "ok":
                uj.resume_version_id = rv.id
                db.commit()
                n += 1
    return {"generated": n}


def h_resume(t: Task) -> dict:
    from ..resume.tailor import generate_resume

    with SessionLocal() as db:
        uj = db.get(UserJob, t.payload["user_job_id"])
        if not uj or uj.user_id != t.user_id:
            return {"error": "not found"}
        rv = generate_resume(db, t.user_id, job=uj.job, user_job_id=uj.id, use_ai=t.payload.get("use_ai", True))
        if rv.status == "ok":
            uj.resume_version_id = rv.id
            db.commit()
        return {"resume_version_id": rv.id, "status": rv.status}


def h_apply(t: Task) -> dict:
    from ..apply.engine import run_attempt

    with SessionLocal() as db:
        att = db.get(ApplicationAttempt, t.payload["attempt_id"])
        if att is None:
            return {"skipped": True}
        if att.mode == "auto":
            last = db.scalar(select(func.max(ApplicationAttempt.finished_at)).where(ApplicationAttempt.user_id == att.user_id, ApplicationAttempt.status == "submitted"))
            if last and (utcnow() - last).total_seconds() < APPLY_SPACING_S:
                Q.enqueue(db, "apply", t.payload, user_id=t.user_id, priority=t.priority, run_after=last + timedelta(seconds=APPLY_SPACING_S), dedupe_key=f"apply:{att.id}:spaced:{int(time.time())}")
                db.commit()
                return {"deferred": "spacing"}
    status = run_attempt(t.payload["attempt_id"])
    if status == "deferred":
        # limit reached: try again tomorrow morning (user's day boundary)
        with SessionLocal() as db:
            Q.enqueue(db, "apply", t.payload, user_id=t.user_id, priority=t.priority, run_after=utcnow() + timedelta(hours=6), dedupe_key=f"apply:{t.payload['attempt_id']}:later")
            db.commit()
    return {"status": status}


def h_email_sync(t: Task) -> dict:
    from ..email.sync import sync_user

    with SessionLocal() as db:
        return sync_user(db, t.user_id)


def h_document(t: Task) -> dict:
    from ..profile.importer import process_document

    with SessionLocal() as db:
        doc = db.get(Document, t.payload["document_id"])
        if not doc:
            return {"error": "missing"}
        r = process_document(db, doc)
        # career bank changed -> rescore recent jobs
        Q.enqueue(db, "rematch", {}, user_id=doc.user_id, priority=6, dedupe_key=f"rematch:{doc.user_id}")
        db.commit()
        return {k: v for k, v in r.items() if k in ("items_added", "items_updated", "skills_added", "error")}


def h_rematch(t: Task) -> dict:
    from ..discovery.runner import match_user

    with SessionLocal() as db:
        return match_user(db, t.user_id, days=30)


def h_calendar_push(t: Task) -> dict:
    from ..calendar.service import push_to_google

    with SessionLocal() as db:
        evs = db.scalars(select(CalendarEvent).where(CalendarEvent.user_id == t.user_id, CalendarEvent.sync_status != "synced", CalendarEvent.start_at >= utcnow())).all()
        return {"synced": sum(1 for e in evs if push_to_google(db, e))}


def h_maintenance(t: Task) -> dict:
    """Daily housekeeping that keeps the free database small and data fresh."""
    from ..health import check_links

    out = {}
    with SessionLocal() as db:
        now = utcnow()
        jr = int(get_setting("job_retention_days") or 45)
        lr = int(get_setting("log_retention_days") or 90)
        # inactive/old jobs nobody acted on
        keep = select(UserJob.job_id).where(UserJob.status.notin_(["discovered"]) | UserJob.starred.is_(True))
        old = db.scalars(select(Job.id).where(Job.first_seen_at < now - timedelta(days=jr), Job.id.notin_(keep))).all()
        if old:
            db.execute(delete(UserJob).where(UserJob.job_id.in_(old), UserJob.status == "discovered"))
            db.execute(delete(Job).where(Job.id.in_(old)))
        out["jobs_deleted"] = len(old)
        out["logs_deleted"] = db.execute(delete(ActivityLog).where(ActivityLog.created_at < now - timedelta(days=lr))).rowcount
        out["notifications_deleted"] = db.execute(delete(Notification).where(Notification.created_at < now - timedelta(days=60), Notification.read_at.is_not(None))).rowcount
        out["tasks_deleted"] = db.execute(delete(Task).where(Task.status.in_(["done", "cancelled"]), Task.finished_at < now - timedelta(days=7))).rowcount
        db.execute(delete(Task).where(Task.status == "failed", Task.finished_at < now - timedelta(days=30)))
        out["cache_deleted"] = db.execute(delete(LLMCache).where(LLMCache.created_at < now - timedelta(days=30))).rowcount
        # old live-view frames
        live_ids = [a.needs.get("live_file_id") for a in db.scalars(select(ApplicationAttempt).where(ApplicationAttempt.finished_at < now - timedelta(days=2))).all() if (a.needs or {}).get("live_file_id")]
        if live_ids:
            db.execute(delete(StoredFile).where(StoredFile.id.in_(live_ids)))
        # stuck attempts
        for att in db.scalars(select(ApplicationAttempt).where(ApplicationAttempt.status == "running", ApplicationAttempt.started_at < now - timedelta(hours=1))).all():
            att.status = "failed"
            att.error = "Worker restarted while this application was running."
            att.finished_at = now
        db.commit()
    out["links"] = check_links(limit=40)
    log_activity("system", "maintenance", f"Maintenance: {out}", data=out)
    return out


HANDLERS = {
    "hunt": h_hunt, "prepare_resumes": h_prepare_resumes, "resume": h_resume, "apply": h_apply, "email_sync": h_email_sync,
    "document": h_document, "rematch": h_rematch, "calendar_push": h_calendar_push, "maintenance": h_maintenance,
}


def run_task(t: Task) -> None:
    fn = HANDLERS.get(t.type)
    with SessionLocal() as db:
        t = db.get(Task, t.id)
        if fn is None:
            Q.fail(db, t, f"unknown task type {t.type}", retry=False)
            return
    try:
        res = fn(t)
        with SessionLocal() as db:
            Q.complete(db, db.get(Task, t.id), res if isinstance(res, dict) else {"result": str(res)})
    except Exception as e:  # noqa: BLE001
        log.exception("task %s failed", t.id)
        with SessionLocal() as db:
            tt = db.get(Task, t.id)
            Q.fail(db, tt, f"{e}\n{traceback.format_exc()[-1500:]}", retry=t.type not in ("apply",))
            log_activity("system", "task_failed", f"Task {t.type} #{t.id} failed: {e}", user_id=t.user_id, level="error")


# ---------------------------------------------------------------------------
# Scheduler tick
# ---------------------------------------------------------------------------
def tick() -> dict:
    """Decide what is due. Safe to call often (also exposed as /api/system/tick for
    hosts that sleep: an external free cron pinger wakes the app and runs it)."""
    from ..apply.engine import queue_auto_applications
    from ..calendar.service import send_due_reminders

    out = {"hunts": 0, "email": 0}
    now = utcnow()
    with SessionLocal() as db:
        Q.requeue_stale(db)
        users = db.scalars(select(User).where(User.is_active.is_(True))).all()
        for u in users:
            a = db.get(AutomationSettings, u.id)
            if a is None:
                continue
            has_profile = db.scalar(select(JobProfile.id).where(JobProfile.user_id == u.id, JobProfile.active.is_(True)))
            if has_profile and hunt_due(a, u, now):
                if Q.enqueue(db, "hunt", {}, user_id=u.id, priority=3, dedupe_key=f"hunt:{u.id}", max_attempts=2):
                    a.last_hunt_at = now  # claim the slot (the hunt updates it again when done)
                    out["hunts"] += 1
            if a.email_enabled:
                acc = db.scalar(select(IntegrationAccount).where(IntegrationAccount.user_id == u.id, IntegrationAccount.status != "revoked"))
                if acc and (a.last_email_sync_at is None or now - a.last_email_sync_at >= timedelta(minutes=EMAIL_EVERY_MIN)):
                    Q.enqueue(db, "email_sync", {}, user_id=u.id, priority=4, dedupe_key=f"email:{u.id}", max_attempts=1)
                    a.last_email_sync_at = now
                    out["email"] += 1
            last_q = _state.setdefault("auto_queue", {}).get(u.id)
            if a.apply_enabled and (last_q is None or now - last_q >= timedelta(minutes=55)):  # hourly top-up of the application queue (within limits)
                queue_auto_applications(db, u.id)
                _state["auto_queue"][u.id] = now
        db.commit()
        send_due_reminders(db)
        last_m = db.scalar(select(func.max(Task.created_at)).where(Task.type == "maintenance"))
        if last_m is None or now - last_m > timedelta(hours=23):
            Q.enqueue(db, "maintenance", {}, priority=9, dedupe_key="maintenance")
            db.commit()
    _state["last_tick"] = now
    return out


def _lane(name: str, types: list[str] | None, exclude: list[str] | None, stop: threading.Event) -> None:
    _state["lanes"][name] = {"busy": None, "since": None}
    while not stop.is_set():
        try:
            with SessionLocal() as db:
                t = Q.claim(db, types=types, exclude=exclude)
            if t is None:
                stop.wait(settings.worker_poll_seconds)
                continue
            _state["lanes"][name] = {"busy": f"{t.type}#{t.id}", "since": utcnow().isoformat()}
            run_task(t)
            _state["lanes"][name] = {"busy": None, "since": None}
        except Exception:  # noqa: BLE001
            log.exception("lane %s error", name)
            stop.wait(10)


HEARTBEAT_KEY = "_worker_heartbeat"


def _heartbeat() -> None:
    """Record that a worker is alive, so a web process without its own worker
    (worker running as a separate process or machine) can still report it."""
    from ...models import SystemSetting

    with SessionLocal() as db:
        row = db.get(SystemSetting, HEARTBEAT_KEY)
        val = {"at": utcnow().isoformat() + "Z", "worker_id": settings.resolved_worker_id, "lanes": {k: (v or {}).get("busy") for k, v in _state["lanes"].items()}}
        if row is None:
            db.add(SystemSetting(key=HEARTBEAT_KEY, value=val, is_secret=False))
        else:
            row.value = val
        db.commit()


def _ticker(stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            tick()
        except Exception:  # noqa: BLE001
            log.exception("tick failed")
        try:
            _heartbeat()
        except Exception:  # noqa: BLE001
            log.exception("heartbeat failed")
        stop.wait(60)


_stop = threading.Event()


def start_background() -> None:
    if _state["running"]:
        return
    _state["running"] = True
    _state["started_at"] = utcnow()
    threading.Thread(target=_ticker, args=(_stop,), daemon=True, name="venator-ticker").start()
    threading.Thread(target=_lane, args=("general", None, BROWSER_TYPES, _stop), daemon=True, name="venator-general").start()
    threading.Thread(target=_lane, args=("general-2", ["email_sync", "resume", "document", "rematch", "calendar_push"], None, _stop), daemon=True, name="venator-light").start()
    if str(get_setting("browser_enabled")).lower() not in ("false", "0", "no"):
        threading.Thread(target=_lane, args=("browser", BROWSER_TYPES, None, _stop), daemon=True, name="venator-browser").start()
    log.info("background worker started (%s)", settings.resolved_worker_id)


def stop_background() -> None:
    _stop.set()
    _state["running"] = False


def worker_state() -> dict:
    out = {"running": _state["running"], "in_process": _state["running"], "last_tick": _state["last_tick"].isoformat() + "Z" if _state["last_tick"] else None,
           "lanes": _state["lanes"], "started_at": _state["started_at"].isoformat() + "Z" if _state["started_at"] else None, "worker_id": settings.resolved_worker_id}
    if not _state["running"]:
        # a worker in another process/machine reports through its heartbeat
        try:
            from ...models import SystemSetting

            with SessionLocal() as db:
                row = db.get(SystemSetting, HEARTBEAT_KEY)
            hb = (row.value if row else None) or {}
            at = datetime.fromisoformat(hb["at"].rstrip("Z")) if hb.get("at") else None
            if at and utcnow() - at < timedelta(minutes=3):
                out.update({"running": True, "last_tick": hb["at"], "worker_id": hb.get("worker_id"), "lanes": {k: {"busy": v} for k, v in (hb.get("lanes") or {}).items()}})
            elif at:
                out["last_heartbeat"] = hb["at"]
        except Exception:  # noqa: BLE001
            log.exception("reading worker heartbeat failed")
    return out
