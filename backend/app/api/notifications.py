"""Notification center + Web Push subscriptions + activity log."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..deps import get_current_user
from ..models import ActivityLog, Notification, PushSubscription, User
from ..services.notify.service import notify, vapid_keys
from .common import iso

router = APIRouter(prefix="/api", tags=["notifications"])


def n_out(n: Notification) -> dict:
    return {"id": n.id, "type": n.type, "title": n.title, "body": n.body, "link": n.link, "severity": n.severity, "read": n.read_at is not None, "created_at": iso(n.created_at)}


@router.get("/notifications")
def list_n(unread: bool = False, limit: int = Query(50, le=200), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(Notification).where(Notification.user_id == user.id)
    if unread:
        q = q.where(Notification.read_at.is_(None))
    rows = db.scalars(q.order_by(Notification.id.desc()).limit(limit)).all()
    cnt = db.scalar(select(func.count()).select_from(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))) or 0
    return {"items": [n_out(n) for n in rows], "unread": cnt}


@router.post("/notifications/read")
def mark_read(ids: list[int] | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if ids:
        q = q.where(Notification.id.in_(ids))
    db.execute(q.values(read_at=utcnow()))
    db.commit()
    return {"ok": True}


@router.get("/push/key")
def push_key(user: User = Depends(get_current_user)):
    pub, _ = vapid_keys()
    return {"public_key": pub}


class SubIn(BaseModel):
    endpoint: str
    keys: dict


@router.post("/push/subscribe")
def subscribe(body: SubIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ex = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if ex:
        ex.user_id, ex.keys = user.id, body.keys
    else:
        db.add(PushSubscription(user_id=user.id, endpoint=body.endpoint, keys=body.keys))
    db.commit()
    return {"ok": True}


@router.post("/push/unsubscribe")
def unsubscribe(body: SubIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ex = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == user.id))
    if ex:
        db.delete(ex)
        db.commit()
    return {"ok": True}


@router.post("/push/test")
def push_test(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = notify(db, user.id, "system", "Test notification", "Push notifications are working 🎯", link="/app/notifications", severity="success",
               force_channels={"push": True, "email": False})
    return {"delivered": n.delivered}


@router.get("/activity")
def activity(category: str = "", level: str = "", page: int = 1, page_size: int = Query(100, le=300), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(ActivityLog).where(ActivityLog.user_id == user.id)
    if category:
        q = q.where(ActivityLog.category.in_(category.split(",")))
    if level:
        q = q.where(ActivityLog.level == level)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    rows = db.scalars(q.order_by(ActivityLog.id.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": [{"id": a.id, "category": a.category, "action": a.action, "message": a.message, "level": a.level, "data": a.data, "at": iso(a.created_at)} for a in rows]}
