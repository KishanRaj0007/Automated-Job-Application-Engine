"""Health check, external tick (wake-up pinger), resource advisor, health monitor."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import get_current_user
from ..models import User
from ..services.health import advisor, health_report

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("select 1"))
    from ..services.scheduler.worker import worker_state

    w = worker_state()
    return {"ok": True, "worker": w["running"], "last_tick": w["last_tick"]}


@router.api_route("/tick", methods=["GET", "POST"])
def external_tick(token: str = Query(""), x_tick_token: str = Header(""), db: Session = Depends(get_db)):
    """For free hosts that sleep: point cron-job.org (free) at /api/system/tick?token=…
    every 10-15 min. It wakes the app, runs the scheduler and drains a few tasks."""
    expected = settings.tick_token
    got = token or x_tick_token
    if not expected or not hmac.compare_digest(expected, got):
        raise HTTPException(403, "Bad tick token (set TICK_TOKEN)")
    from ..services.scheduler.worker import start_background, tick

    start_background()  # make sure lanes are alive after a cold start
    return {"ok": True, "scheduled": tick()}


@router.get("/advisor")
def my_advisor(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return advisor(db, None if user.is_admin else user.id)


@router.get("/health-report")
def my_health(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return health_report(db, user.id)
