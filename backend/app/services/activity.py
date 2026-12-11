"""Timestamped automation/activity log."""
from __future__ import annotations

import logging
from typing import Any

from ..db import SessionLocal
from ..models import ActivityLog

logger = logging.getLogger("venator")


def log_activity(
    category: str,
    action: str,
    message: str,
    user_id: int | None = None,
    level: str = "info",
    data: dict[str, Any] | None = None,
    db=None,
) -> None:
    """Write an activity log row. Uses its own session unless one is given so
    that logging never interferes with the caller's transaction."""
    getattr(logger, "warning" if level == "warning" else ("error" if level == "error" else "info"))(
        "[%s/%s] u=%s %s", category, action, user_id, message
    )
    own = db is None
    s = db or SessionLocal()
    try:
        s.add(ActivityLog(user_id=user_id, category=category, action=action, message=message[:4000], level=level, data=data or {}))
        if own:
            s.commit()
        else:
            s.flush()
    except Exception:  # logging must never break the pipeline
        logger.exception("failed to write activity log")
        if own:
            s.rollback()
    finally:
        if own:
            s.close()
