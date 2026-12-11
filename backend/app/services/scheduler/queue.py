"""A tiny durable task queue stored in the database (no Redis needed)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from ...config import settings
from ...db import utcnow
from ...models import Task


def enqueue(db: Session, type_: str, payload: dict | None = None, user_id: int | None = None, priority: int = 5,
            dedupe_key: str = "", run_after: datetime | None = None, max_attempts: int = 3) -> Task | None:
    if dedupe_key:
        ex = db.scalar(select(Task).where(Task.dedupe_key == dedupe_key, Task.status.in_(["queued", "running"])))
        if ex:
            return ex
    t = Task(type=type_, payload=payload or {}, user_id=user_id, priority=priority, dedupe_key=dedupe_key,
             run_after=run_after or utcnow(), max_attempts=max_attempts)
    db.add(t)
    db.flush()
    return t


def claim(db: Session, types: list[str] | None = None, exclude: list[str] | None = None, worker: str | None = None) -> Task | None:
    worker = worker or settings.resolved_worker_id
    now = utcnow()
    q = select(Task).where(Task.status == "queued", Task.run_after <= now)
    if types:
        q = q.where(Task.type.in_(types))
    if exclude:
        q = q.where(Task.type.not_in(exclude))
    q = q.order_by(Task.priority, Task.id).limit(1)
    if not settings.is_sqlite:
        q = q.with_for_update(skip_locked=True)
    t = db.scalar(q)
    if t is None:
        return None
    # optimistic claim (works on SQLite too)
    res = db.execute(update(Task).where(Task.id == t.id, Task.status == "queued").values(
        status="running", locked_by=worker, locked_at=now, started_at=now, attempts=Task.attempts + 1))
    db.commit()
    if res.rowcount != 1:
        return None
    db.refresh(t)
    return t


def complete(db: Session, t: Task, result: dict | None = None) -> None:
    t.status = "done"
    t.result = result or {}
    t.finished_at = utcnow()
    db.commit()


def fail(db: Session, t: Task, error: str, retry: bool = True) -> None:
    t.error = error[:4000]
    if retry and t.attempts < t.max_attempts:
        t.status = "queued"
        t.run_after = utcnow() + timedelta(minutes=2 * (2 ** (t.attempts - 1)))
        t.locked_by = ""
    else:
        t.status = "failed"
        t.finished_at = utcnow()
    db.commit()


def requeue_stale(db: Session, minutes: int = 45) -> int:
    """Tasks left 'running' by a crashed/restarted worker go back to the queue."""
    cutoff = utcnow() - timedelta(minutes=minutes)
    res = db.execute(update(Task).where(Task.status == "running", or_(Task.locked_at < cutoff, Task.locked_at.is_(None))).values(status="queued", locked_by=""))
    db.commit()
    return res.rowcount or 0
