"""Registration, login, logout, sessions, forgot/reset password."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db, utcnow
from ..deps import SESSION_COOKIE, csrf_protect, get_current_user, get_optional_user
from ..models import AuthSession, AutomationSettings, Invite, PasswordResetToken, Profile, User
from ..security import hash_password, login_limiter, needs_rehash, new_token, reset_limiter, token_hash, validate_password_strength, verify_password
from ..services.activity import log_activity
from ..services.settings_store import get_setting

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default="", max_length=200)
    invite: str = ""
    timezone: str = "Asia/Kolkata"


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)
    remember: bool = True


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=200)


class ChangePasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=8, max_length=200)


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "is_admin": u.is_admin, "timezone": u.timezone, "onboarding": u.onboarding or {},
            "created_at": u.created_at.isoformat() + "Z"}


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else ""))[:64]


def _start_session(db: Session, user: User, request: Request, response: Response, remember: bool = True) -> None:
    token = new_token()
    days = settings.session_days if remember else 1
    db.add(AuthSession(user_id=user.id, token_hash=token_hash(token), expires_at=utcnow() + timedelta(days=days),
                       user_agent=(request.headers.get("user-agent") or "")[:400], ip=_client_ip(request)))
    user.last_login_at = utcnow()
    db.commit()
    response.set_cookie(SESSION_COOKIE, token, max_age=days * 86400 if remember else None, httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")


def _bootstrap_user(db: Session, user: User) -> None:
    db.add(Profile(user_id=user.id, full_name=user.name, email=user.email, facts={}))
    db.add(AutomationSettings(user_id=user.id, schedule={"mode": "daily", "times": ["08:00", "19:00"], "weekdays": [0, 1, 2, 3, 4, 5, 6]},
                              apply_rules={"min_score": 60, "eligibility": ["eligible", "likely"], "job_types": [], "only_whitelist": False,
                                           "allow_generic": True, "ai_answers": True, "auto_consent": False, "max_age_days": 21}))
    from ..models import JobProfile
    from ..services.profile.defaults import default_job_profile

    db.add(JobProfile(user_id=user.id, name="My first hunt", active=True, config=default_job_profile()))


@router.get("/status")
def auth_status(db: Session = Depends(get_db), user: User | None = Depends(get_optional_user)):
    n = db.scalar(select(func.count()).select_from(User)) or 0
    mode = get_setting("registration_mode") or "invite"
    return {"authenticated": user is not None, "user": user_out(user) if user else None, "needs_setup": n == 0,
            "registration": "open" if n == 0 else mode, "smtp": bool(get_setting("smtp_host"))}


@router.post("/register", dependencies=[Depends(csrf_protect)])
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not login_limiter.hit("reg:" + _client_ip(request)):
        raise HTTPException(429, "Too many attempts – try again later")
    email = body.email.lower().strip()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(400, "An account with this e-mail already exists")
    err = validate_password_strength(body.password)
    if err:
        raise HTTPException(400, err)
    n = db.scalar(select(func.count()).select_from(User)) or 0
    mode = get_setting("registration_mode") or "invite"
    invite = None
    if n > 0:
        if mode == "closed":
            raise HTTPException(403, "Registration is closed")
        if mode == "invite":
            invite = db.scalar(select(Invite).where(Invite.code == body.invite.strip(), Invite.used_at.is_(None)))
            if not invite or (invite.expires_at and invite.expires_at < utcnow()) or (invite.email and invite.email.lower() != email):
                raise HTTPException(403, "A valid invite code is required (ask the administrator)")
    is_admin = n == 0 or (settings.admin_email and email == settings.admin_email.lower())
    user = User(email=email, name=body.name.strip() or email.split("@")[0], password_hash=hash_password(body.password), is_admin=bool(is_admin),
                timezone=body.timezone or "Asia/Kolkata", ics_token=new_token(24), onboarding={})
    db.add(user)
    db.flush()
    if invite:
        invite.used_by = user.id
        invite.used_at = utcnow()
    _bootstrap_user(db, user)
    db.commit()
    log_activity("auth", "registered", f"New account {email}{' (admin)' if is_admin else ''}", user_id=user.id)
    _start_session(db, user, request, response, True)
    return {"user": user_out(user)}


@router.post("/login", dependencies=[Depends(csrf_protect)])
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    key = f"login:{_client_ip(request)}:{body.email.lower()}"
    if not login_limiter.hit(key):
        raise HTTPException(429, "Too many failed attempts – wait 15 minutes")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower().strip()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong e-mail or password")
    if not user.is_active:
        raise HTTPException(403, "This account is disabled")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    login_limiter.reset(key)
    _start_session(db, user, request, response, body.remember)
    log_activity("auth", "login", f"Login from {_client_ip(request)}", user_id=user.id)
    return {"user": user_out(user)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    csrf_protect(request)
    tok = request.cookies.get(SESSION_COOKIE)
    if tok:
        s = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(tok)))
        if s:
            s.revoked = True
            db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_out(user)


class MeIn(BaseModel):
    name: str | None = None
    timezone: str | None = None
    onboarding: dict | None = None


@router.patch("/me")
def update_me(body: MeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from zoneinfo import ZoneInfo

    if body.name is not None:
        user.name = body.name.strip()[:200]
    if body.timezone:
        try:
            ZoneInfo(body.timezone)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "Unknown time zone")
        user.timezone = body.timezone
    if body.onboarding is not None:
        user.onboarding = {**(user.onboarding or {}), **body.onboarding}
    db.commit()
    return user_out(user)


@router.post("/change-password")
def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(body.current, user.password_hash):
        raise HTTPException(400, "Current password is wrong")
    err = validate_password_strength(body.new)
    if err:
        raise HTTPException(400, err)
    user.password_hash = hash_password(body.new)
    # sign out every other session
    cur = getattr(request.state, "session_id", None)
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked.is_(False))).all():
        if s.id != cur:
            s.revoked = True
    db.commit()
    log_activity("auth", "password_changed", "Password changed; other sessions signed out", user_id=user.id)
    return {"ok": True}


@router.get("/sessions")
def sessions(request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cur = getattr(request.state, "session_id", None)
    rows = db.scalars(select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked.is_(False), AuthSession.expires_at > utcnow()).order_by(AuthSession.last_seen_at.desc())).all()
    return [{"id": s.id, "user_agent": s.user_agent, "ip": s.ip, "created_at": s.created_at.isoformat() + "Z", "last_seen_at": s.last_seen_at.isoformat() + "Z", "current": s.id == cur} for s in rows]


@router.delete("/sessions/{sid}")
def revoke_session(sid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = db.get(AuthSession, sid)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "Not found")
    s.revoked = True
    db.commit()
    return {"ok": True}


def create_reset_token(db: Session, user: User, hours: int = 2) -> str:
    tok = new_token()
    db.add(PasswordResetToken(user_id=user.id, token_hash=token_hash(tok), expires_at=utcnow() + timedelta(hours=hours)))
    db.commit()
    return tok


@router.post("/forgot", dependencies=[Depends(csrf_protect)])
def forgot(body: ForgotIn, request: Request, db: Session = Depends(get_db)):
    from ..services.notify.service import send_email, smtp_configured

    if not reset_limiter.hit("forgot:" + _client_ip(request)):
        raise HTTPException(429, "Too many requests – try again later")
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.lower().strip(), User.is_active.is_(True)))
    sent = False
    if user and smtp_configured():
        tok = create_reset_token(db, user)
        base = (get_setting("public_url") or str(request.base_url)).rstrip("/")
        link = f"{base}/reset-password?token={tok}"
        sent = send_email(user.email, "Reset your Venator password",
                          f"Someone asked to reset your Venator password. Use this link within 2 hours:\n\n{link}\n\nIf it wasn't you, ignore this e-mail.",
                          f'<p>Someone asked to reset your Venator password.</p><p><a href="{link}">Reset password</a> (valid for 2 hours)</p><p>If it wasn\'t you, ignore this e-mail.</p>')
        log_activity("auth", "reset_requested", "Password reset e-mail sent" if sent else "Password reset e-mail FAILED", user_id=user.id, level="info" if sent else "error")
    # same answer whether or not the account exists (no user enumeration)
    return {"ok": True, "email_configured": smtp_configured(),
            "message": "If an account exists for that e-mail, a reset link has been sent." if smtp_configured()
            else "E-mail sending is not configured on this server – ask the administrator for a reset link (Admin → Users)."}


@router.post("/reset", dependencies=[Depends(csrf_protect)])
def reset(body: ResetIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not reset_limiter.hit("reset:" + _client_ip(request)):
        raise HTTPException(429, "Too many requests")
    prt = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash(body.token)))
    if not prt or prt.used_at or prt.expires_at < utcnow():
        raise HTTPException(400, "This reset link is invalid or has expired")
    err = validate_password_strength(body.password)
    if err:
        raise HTTPException(400, err)
    user = db.get(User, prt.user_id)
    user.password_hash = hash_password(body.password)
    prt.used_at = utcnow()
    for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id)).all():
        s.revoked = True
    db.commit()
    log_activity("auth", "password_reset", "Password reset via link; all sessions signed out", user_id=user.id)
    _start_session(db, user, request, response, True)
    return {"user": user_out(user)}
