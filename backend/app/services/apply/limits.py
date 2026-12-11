"""Application limits (per user per day / week, plus an admin-wide daily cap) and
duplicate-application protection."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...db import utcnow
from ...models import ApplicationAttempt, AutomationSettings, Job, User, UserJob
from ..settings_store import get_setting

COUNTED = ("submitted",)


def _tz(user: User | None) -> ZoneInfo:
    try:
        return ZoneInfo((user.timezone if user else "") or "Asia/Kolkata")
    except Exception:  # noqa: BLE001
        return ZoneInfo("Asia/Kolkata")


def local_day_start_utc(user: User | None, now: datetime | None = None) -> datetime:
    tz = _tz(user)
    now = (now or utcnow()).replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def local_week_start_utc(user: User | None, now: datetime | None = None) -> datetime:
    tz = _tz(user)
    now = (now or utcnow()).replace(tzinfo=ZoneInfo("UTC")).astimezone(tz)
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


@dataclass
class LimitStatus:
    daily_limit: int
    weekly_limit: int
    today: int
    week: int
    global_cap: int
    global_today: int
    in_flight: int

    @property
    def remaining_today(self) -> int:
        r = min(self.daily_limit - self.today, self.weekly_limit - self.week)
        return max(0, r - self.in_flight)

    def as_dict(self) -> dict:
        return {
            "daily_limit": self.daily_limit, "weekly_limit": self.weekly_limit, "today": self.today, "week": self.week,
            "global_cap": self.global_cap, "global_today": self.global_today, "in_flight": self.in_flight,
            "remaining_today": self.remaining_today, "remaining_week": max(0, self.weekly_limit - self.week),
        }


def _count(db: Session, since: datetime, user_id: int | None = None) -> int:
    q = select(func.count()).select_from(ApplicationAttempt).where(ApplicationAttempt.status.in_(COUNTED), ApplicationAttempt.finished_at >= since)
    if user_id is not None:
        q = q.where(ApplicationAttempt.user_id == user_id)
    n = db.scalar(q) or 0
    # manual/assisted applications marked by the user count too (they used the day's energy as well)
    q2 = select(func.count()).select_from(UserJob).where(UserJob.applied_at >= since, UserJob.applied_via.in_(["manual", "assisted"]))
    if user_id is not None:
        q2 = q2.where(UserJob.user_id == user_id)
    return n + (db.scalar(q2) or 0)


def limit_status(db: Session, user_id: int) -> LimitStatus:
    user = db.get(User, user_id)
    a = db.get(AutomationSettings, user_id)
    daily = a.daily_limit if a else 30
    weekly = a.weekly_limit if a else 150
    ov = (a.admin_overrides if a else {}) or {}
    if ov.get("max_daily"):
        daily = min(daily, int(ov["max_daily"]))
    if ov.get("max_weekly"):
        weekly = min(weekly, int(ov["max_weekly"]))
    gcap = int(get_setting("global_daily_apply_cap") or 0)  # admin hard cap per user per day
    if gcap:
        daily = min(daily, gcap)
    in_flight = db.scalar(select(func.count()).select_from(ApplicationAttempt).where(
        ApplicationAttempt.user_id == user_id, ApplicationAttempt.status.in_(["queued", "running"]), ApplicationAttempt.mode == "auto")) or 0
    return LimitStatus(
        daily_limit=daily, weekly_limit=weekly,
        today=_count(db, local_day_start_utc(user), user_id), week=_count(db, local_week_start_utc(user), user_id),
        global_cap=gcap, global_today=0, in_flight=in_flight,
    )


def already_applied(db: Session, user_id: int, job: Job) -> str | None:
    """Return a reason string if this user already applied to this job (or the same
    opening seen on another platform / reposted), else None."""
    ids = {job.id}
    if job.repost_of_id:
        ids.add(job.repost_of_id)
    same_fp = db.scalars(select(Job.id).where(Job.fingerprint == job.fingerprint)).all()
    ids.update(same_fp)
    reposts = db.scalars(select(Job.id).where(Job.repost_of_id.in_(list(ids)))).all()
    ids.update(reposts)
    uj = db.scalars(select(UserJob).where(UserJob.user_id == user_id, UserJob.job_id.in_(list(ids)), UserJob.applied_at.is_not(None))).first()
    if uj:
        return f"already applied on {uj.applied_at:%d %b %Y} (job #{uj.job_id})"
    att = db.scalars(select(ApplicationAttempt).join(UserJob, UserJob.id == ApplicationAttempt.user_job_id).where(
        ApplicationAttempt.user_id == user_id, UserJob.job_id.in_(list(ids)), ApplicationAttempt.status == "submitted")).first()
    if att:
        return "an earlier automatic application was submitted"
    return None
