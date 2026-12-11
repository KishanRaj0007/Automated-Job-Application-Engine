from __future__ import annotations

from datetime import timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db, utcnow
from .models import AuthSession, User
from .security import token_hash

SESSION_COOKIE = "venator_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def csrf_protect(request: Request) -> None:
    """Mutating requests must carry a custom header. Browsers cannot attach
    custom headers to cross-site requests without a CORS pre-flight (which we
    never allow), so this blocks CSRF together with SameSite=Lax cookies."""
    if request.method in SAFE_METHODS:
        return
    if request.headers.get("x-requested-with", "").lower() != "venator":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing CSRF header")


def _session_from_request(request: Request, db: Session) -> AuthSession | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(token)))
    if not sess or sess.revoked or sess.expires_at < utcnow():
        return None
    return sess


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    sess = _session_from_request(request, db)
    if not sess:
        return None
    user = db.get(User, sess.user_id)
    if not user or not user.is_active:
        return None
    now = utcnow()
    if (now - sess.last_seen_at) > timedelta(minutes=5):
        sess.last_seen_at = now
        # sliding expiry
        sess.expires_at = max(sess.expires_at, now + timedelta(days=settings.session_days))
        db.commit()
    request.state.session_id = sess.id
    return user


def get_current_user(
    request: Request,
    user: User | None = Depends(get_optional_user),
) -> User:
    csrf_protect(request)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return user


def get_admin_user(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin only")
    return user
