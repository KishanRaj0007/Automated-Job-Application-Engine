"""Automatic application engine.

Flow for one ApplicationAttempt:
  limits + duplicate check -> tailored resume -> open the ATS application form ->
  fill every field from verified data -> unanswered required questions go to the
  user (attempt = waiting_input, answers are remembered for next time) ->
  CAPTCHA / OTP / consent -> the user takes over the live page or confirms ->
  submit (mode=auto) or stop before submitting (dry_run / review) -> record the
  confirmation, screenshot, answers and resume version."""
from __future__ import annotations

import json
import logging
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db import SessionLocal, utcnow
from ...models import ApplicationAttempt, AutomationSettings, CompanyList, Job, ResumeVersion, StatusEvent, StoredFile, UserJob
from ..activity import log_activity
from ..llm.client import LLMUnavailable, chat_json
from ..llm.client import is_available as llm_available
from ..settings_store import get_setting
from ..skills.extract import canonical, extract_skills
from ..storage import read_file, save_file
from . import browser as B
from .answers import Facts, answer_for, build_facts, is_consent_question, load_bank, pick_option, remember_answer
from .limits import already_applied, limit_status

log = logging.getLogger("venator.apply")

SUPPORTED_HOSTS = {
    "greenhouse": ("greenhouse.io",),
    "lever": ("lever.co",),
    "ashby": ("ashbyhq.com",),
    "workable": ("workable.com",),
    "recruitee": ("recruitee.com",),
    "smartrecruiters": ("smartrecruiters.com",),
}
ASSISTED_HOSTS = {
    "linkedin.com": "LinkedIn requires your login and its terms forbid automated applications – use the prepared resume and answers to apply in one click.",
    "naukri.com": "Naukri requires your login and forbids automation – apply with the prepared resume.",
    "indeed.": "Indeed requires login and blocks automation – apply with the prepared resume.",
    "internshala.com": "Internshala requires your login – apply with the prepared resume and answers.",
    "myworkdayjobs.com": "Workday needs a per-company candidate account (email verification) – apply with the prepared resume and answers.",
    "workday.com": "Workday needs a per-company candidate account – apply with the prepared resume and answers.",
    "wellfound.com": "Wellfound requires your login – apply with the prepared resume.",
    "angel.co": "Wellfound requires your login – apply with the prepared resume.",
    "instahyre.com": "Instahyre requires your login – apply with the prepared resume.",
    "glassdoor.": "Glassdoor requires login – apply with the prepared resume.",
    "foundit.": "foundit requires login – apply with the prepared resume.",
    "taleo.net": "Taleo needs a candidate account – apply with the prepared resume and answers.",
    "successfactors.": "SuccessFactors needs a candidate account – apply with the prepared resume and answers.",
    "icims.com": "iCIMS needs a candidate account – apply with the prepared resume and answers.",
}


def classify_target(url: str) -> tuple[str, str]:
    """Return (adapter, reason). adapter '' means assisted only."""
    host = (urlparse(url or "").hostname or "").lower()
    if not host:
        return "", "No application link."
    for key, reason in ASSISTED_HOSTS.items():
        if key in host:
            return "", reason
    for name, hosts in SUPPORTED_HOSTS.items():
        if any(host.endswith(h) for h in hosts):
            return name, ""
    return "generic", ""


def resolve_apply_url(job: Job) -> str:
    url = (job.apply_url or "").strip()
    adapter, _ = classify_target(url)
    u = url.rstrip("/")
    if adapter == "lever" and not u.endswith("/apply"):
        return u + "/apply"
    if adapter == "ashby" and not u.endswith("/application"):
        return u + "/application"
    if adapter == "workable" and "/apply" not in u:
        return u + "/apply/"
    return url


# ---------------------------------------------------------------------------
# AI answers for open questions (only from verified facts)
# ---------------------------------------------------------------------------
AI_ANSWER_PROMPT = """You fill job-application questions for a candidate using ONLY the facts given.
Rules: never invent experience, skills, numbers, employers, visas or preferences. If the facts do not determine
the answer, return null. For options, answer with one option text exactly. Keep free-text answers under 90 words,
first person, specific to the role, mentioning only projects/skills present in the facts.
Return JSON {"answers":[{"id":"...","answer":"..." or null}]}"""


def ai_answers(questions: list[dict], facts: Facts, job: Job, db: Session, user_id: int) -> dict[str, str]:
    if not questions or not llm_available():
        return {}
    from ..matching.context import build_context

    ctx = build_context(db, user_id)
    projects = [{"title": i.title, "tech": i.tech, "summary": i.text[:300]} for i in ctx.items if i.kind in ("project", "experience", "internship")][:8]
    fact_view = {k: v for k, v in facts.values.items() if k not in ("date_of_birth", "address", "current_ctc")}
    payload = {
        "job": {"title": job.title, "company": job.company_name, "location": job.location},
        "facts": fact_view, "skills": facts.skills[:60], "experience_and_projects": projects,
        "questions": [{"id": q["id"], "question": q["label"], "options": q.get("options") or None, "kind": q["kind"]} for q in questions],
    }
    try:
        data = chat_json([{"role": "system", "content": AI_ANSWER_PROMPT}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False, default=str)[:12000]}],
                         purpose="form_answers", max_tokens=1800, temperature=0.2)
    except (LLMUnavailable, ValueError):
        return {}
    have = {canonical(s) for s in facts.skills}
    out = {}
    for a in (data.get("answers") if isinstance(data, dict) else None) or []:
        if not isinstance(a, dict) or not a.get("answer"):
            continue
        text = str(a["answer"]).strip()
        extra = [s for s in extract_skills(text) if canonical(s) not in have]
        if extra:
            continue  # mentions a skill the candidate does not have -> discard
        out[str(a.get("id"))] = text
    return out


# ---------------------------------------------------------------------------
# Filling
# ---------------------------------------------------------------------------
class NeedsInput(Exception):
    def __init__(self, kind: str, questions: list[dict] | None = None, message: str = ""):
        super().__init__(message or kind)
        self.kind = kind
        self.questions = questions or []
        self.message = message


def _option_labels(f: dict) -> list[str]:
    if f["kind"] == "select":
        return [o for o in f.get("options") or []]
    return [o["label"] for o in f.get("options") or []]


def _fill_combobox(page, el, answer: str) -> bool:
    try:
        el.click(timeout=4000)
        el.fill("")
        el.type(answer[:60], delay=20)
        page.wait_for_timeout(700)
        opts = page.locator('[role="option"]:visible')
        texts = [opts.nth(i).inner_text(timeout=1000).strip() for i in range(min(opts.count(), 40))]
        choice = pick_option(answer, texts)
        if choice is None and texts and len(texts) <= 8 and re.search(r"[a-z]{3}", answer.lower()):
            choice = next((t for t in texts if answer.lower()[:4] in t.lower()), None)
        if choice is None:
            el.press("Escape")
            return False
        opts.nth(texts.index(choice)).click(timeout=4000)
        return True
    except Exception:  # noqa: BLE001
        return False


def fill_form(page, facts: Facts, bank, job: Job, resume_path: str, user_answers: dict, auto_consent: bool, attempt_log: list) -> tuple[list[dict], list[dict]]:
    """Fill visible fields. Returns (answers_used, unanswered_required)."""
    used: list[dict] = []
    missing: list[dict] = []
    fields = B.collect_fields(page)
    # uploads first (some ATS parse the resume and pre-fill fields)
    resume_done = False
    for f in fields:
        if f["kind"] != "file":
            continue
        lab = (f.get("label") or "").lower()
        if re.search(r"cover", lab):
            continue
        if re.search(r"resume|cv|curriculum", lab) or not resume_done:
            try:
                B.loc(page, f["id"]).set_input_files(resume_path, timeout=10000)
                used.append({"label": f.get("label") or "Resume", "value": Path(resume_path).name, "source": "resume"})
                resume_done = True
                page.wait_for_timeout(2500)
            except Exception as e:  # noqa: BLE001
                attempt_log.append({"t": time.time(), "msg": f"resume upload failed: {e}"})
    if resume_done:
        fields = B.collect_fields(page)
    for f in fields:
        kind, label = f["kind"], f.get("label") or ""
        if kind == "file":
            if f.get("required") and re.search(r"cover", label, re.I) and not any(u["source"] == "resume" and "cover" in u["label"].lower() for u in used):
                missing.append({"id": f["id"], "label": label, "kind": "file", "note": "Cover-letter file required"})
            continue
        if kind == "checkbox":
            if f.get("checked"):
                continue
            if is_consent_question(label):
                if auto_consent:
                    B.loc(page, f["id"]).check(force=True, timeout=4000)
                    used.append({"label": label, "value": "checked", "source": "consent"})
                elif f.get("required"):
                    missing.append({"id": f["id"], "label": label, "kind": "consent"})
                continue
            ans = user_answers.get(label) or answer_for(label, facts, bank, job)[0]
            if ans and ans.lower().startswith("y"):
                B.loc(page, f["id"]).check(force=True, timeout=4000)
                used.append({"label": label, "value": "checked", "source": "profile"})
            elif f.get("required"):
                missing.append({"id": f["id"], "label": label, "kind": "checkbox"})
            continue
        # skip already-filled text fields (e.g. pre-filled by resume parsing) unless empty
        if kind in ("text", "textarea") and (f.get("value") or "").strip():
            used.append({"label": label, "value": f["value"], "source": "prefilled"})
            continue
        if kind == "select" and f.get("value"):
            continue
        if kind in ("radio", "checkgroup") and any(o.get("checked") for o in f.get("options") or []):
            continue
        ans, source = (user_answers[label], "user") if label in user_answers else answer_for(label, facts, bank, job)
        if ans is None:
            if f.get("required"):
                missing.append({"id": f["id"], "label": label, "kind": kind, "options": _option_labels(f) or None})
            continue
        ok = False
        try:
            el = B.loc(page, f["id"])
            if kind in ("text", "textarea"):
                if f.get("type") == "date" and not re.match(r"\d{4}-\d{2}-\d{2}", ans):
                    ok = False
                else:
                    el.fill(str(ans), timeout=5000)
                    ok = True
            elif kind == "select":
                choice = pick_option(ans, f.get("options") or [])
                if choice:
                    el.select_option(label=choice, timeout=5000)
                    ok = True
                    ans = choice
            elif kind == "radio":
                choice = pick_option(ans, [o["label"] for o in f["options"]])
                if choice:
                    oid = next(o["id"] for o in f["options"] if o["label"] == choice)
                    B.loc(page, oid).check(force=True, timeout=5000)
                    ok = True
                    ans = choice
            elif kind == "checkgroup":
                wanted = [a.strip() for a in re.split(r"[;,]", ans) if a.strip()]
                for w in wanted:
                    choice = pick_option(w, [o["label"] for o in f["options"]])
                    if choice:
                        oid = next(o["id"] for o in f["options"] if o["label"] == choice)
                        B.loc(page, oid).check(force=True, timeout=5000)
                        ok = True
            elif kind == "combobox":
                ok = _fill_combobox(page, el, ans)
        except Exception as e:  # noqa: BLE001
            attempt_log.append({"t": time.time(), "msg": f"could not fill '{label[:60]}': {str(e)[:150]}"})
            ok = False
        if ok:
            used.append({"label": label, "value": ans, "source": source})
        elif f.get("required"):
            missing.append({"id": f["id"], "label": label, "kind": kind, "options": _option_labels(f) or None, "suggested": ans})
    return used, missing


# ---------------------------------------------------------------------------
# Live hand-over (CAPTCHA / OTP / anything unusual): the user drives the page
# from the website through screenshots + relayed clicks and key presses.
# ---------------------------------------------------------------------------
def _save_live_frame(db: Session, att: ApplicationAttempt, png: bytes) -> None:
    fid = (att.needs or {}).get("live_file_id")
    sf = db.get(StoredFile, fid) if fid else None
    if sf is None:
        sf = save_file(db, att.user_id, f"live_{att.id}.jpg", png, "image/jpeg")
        att.needs = {**(att.needs or {}), "live_file_id": sf.id}
    else:
        sf.data = png
        sf.size = len(png)
        sf.created_at = utcnow()
    att.needs = {**(att.needs or {}), "frame_at": time.time()}


def live_session(page, attempt_id: int, reason: str, done_check, timeout_s: int = 600) -> str:
    """Hand the page to the user. Returns 'done', 'cancelled' or 'timeout'."""
    from ..notify.service import notify

    with SessionLocal() as db:
        att = db.get(ApplicationAttempt, attempt_id)
        att.status = "needs_action"
        att.needs = {**(att.needs or {}), "type": "live", "reason": reason, "started": time.time(), "expires": time.time() + timeout_s}
        att.user_input = {"events": []}
        db.commit()
        notify(db, att.user_id, "action_needed", "Your help is needed to finish an application", f"{reason} – open the Action Center to take over the page.", link=f"/actions?attempt={attempt_id}", severity="warning")
    deadline = time.time() + timeout_s
    last_frame = 0.0
    while time.time() < deadline:
        with SessionLocal() as db:
            att = db.get(ApplicationAttempt, attempt_id)
            ui = dict(att.user_input or {})
            events = list(ui.get("events") or [])
            if events:
                att.user_input = {**ui, "events": []}
                db.commit()
            for ev in events:
                try:
                    t = ev.get("type")
                    if t == "click":
                        page.mouse.click(float(ev["x"]), float(ev["y"]))
                    elif t == "type":
                        page.keyboard.type(str(ev.get("text", ""))[:500], delay=30)
                    elif t == "key":
                        page.keyboard.press(str(ev.get("key", ""))[:30])
                    elif t == "scroll":
                        page.mouse.wheel(0, float(ev.get("dy", 300)))
                    elif t == "done":
                        return "done"
                    elif t == "cancel":
                        return "cancelled"
                except Exception as e:  # noqa: BLE001
                    log.info("live event failed: %s", e)
                page.wait_for_timeout(250)
            if time.time() - last_frame > 1.2 or events:
                try:
                    png = page.screenshot(type="jpeg", quality=55)
                    _save_live_frame(db, att, png)
                    db.commit()
                    last_frame = time.time()
                except Exception:  # noqa: BLE001
                    pass
        try:
            if done_check():
                return "done"
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.4)
    return "timeout"


# ---------------------------------------------------------------------------
# Attempt runner
# ---------------------------------------------------------------------------
def _log(att: ApplicationAttempt, msg: str) -> None:
    att.log = list(att.log or []) + [{"t": utcnow().isoformat(timespec="seconds"), "msg": msg[:500]}]


def _finish(db: Session, att: ApplicationAttempt, status: str, error: str = "", page=None) -> None:
    att.status = status
    att.error = error[:3000]
    att.finished_at = utcnow()
    if page is not None:
        try:
            png = page.screenshot(full_page=True, type="jpeg", quality=60)
            sf = save_file(db, att.user_id, f"application_{att.id}.jpg", png, "image/jpeg")
            att.screenshot_file_id = sf.id
        except Exception:  # noqa: BLE001
            pass
    db.commit()


def _ensure_resume(db: Session, uj: UserJob) -> ResumeVersion | None:
    rv = db.get(ResumeVersion, uj.resume_version_id) if uj.resume_version_id else None
    if rv and rv.status == "ok" and rv.pdf_file_id:
        return rv
    from ..resume.tailor import generate_resume

    rv = generate_resume(db, uj.user_id, job=uj.job, user_job_id=uj.id)
    if rv.status == "ok":
        uj.resume_version_id = rv.id
        db.commit()
        return rv
    return None


def mark_applied(db: Session, uj: UserJob, via: str, resume_version_id: int | None, reason: str) -> None:
    prev = uj.status
    uj.status = "applied"
    uj.applied_at = uj.applied_at or utcnow()
    uj.applied_via = via
    uj.queued_for_apply = False
    if resume_version_id:
        uj.resume_version_id = resume_version_id
    db.add(StatusEvent(user_id=uj.user_id, user_job_id=uj.id, from_status=prev, to_status="applied", reason=reason[:300], source="auto" if via == "auto" else "user"))


def run_attempt(attempt_id: int) -> str:
    from ..notify.service import notify

    db = SessionLocal()
    try:
        att = db.get(ApplicationAttempt, attempt_id)
        if att is None or att.status not in ("queued", "running"):
            return "skipped"
        uj = db.get(UserJob, att.user_job_id)
        job = uj.job
        att.status = "running"
        att.started_at = utcnow()
        _log(att, f"Starting ({att.mode}) for {job.company_name} – {job.title}")
        db.commit()

        if str(get_setting("browser_enabled")).lower() in ("false", "0", "no"):
            _finish(db, att, "failed", "Browser automation is disabled by the administrator.")
            return att.status
        auto = db.get(AutomationSettings, att.user_id)
        rules = (auto.apply_rules if auto else {}) or {}
        dup = already_applied(db, att.user_id, job)
        if dup and att.mode != "dry_run":
            _log(att, f"Duplicate prevented: {dup}")
            _finish(db, att, "cancelled", f"Duplicate prevented: {dup}")
            return att.status
        bl = db.scalar(select(CompanyList).where(CompanyList.user_id == att.user_id, CompanyList.company_id == job.company_id, CompanyList.list_type == "blacklist")) if job.company_id else None
        if bl:
            _finish(db, att, "cancelled", "Company is on your blacklist.")
            return att.status
        if att.mode == "auto":
            lim = limit_status(db, att.user_id)
            if lim.today >= lim.daily_limit or lim.week >= lim.weekly_limit:
                att.status = "queued"
                att.started_at = None
                _log(att, "Application limit reached – kept in queue for the next window.")
                db.commit()
                return "deferred"
        url = resolve_apply_url(job)
        adapter, reason = classify_target(url)
        att.adapter = adapter or "assisted"
        if not adapter:
            att.needs = {"type": "assisted", "reason": reason, "url": job.apply_url}
            _finish(db, att, "unsupported", reason)
            return att.status
        if adapter == "generic" and not rules.get("allow_generic", True):
            att.needs = {"type": "assisted", "reason": "Generic career sites are disabled in your auto-apply rules.", "url": job.apply_url}
            _finish(db, att, "unsupported", att.needs["reason"])
            return att.status

        rv = _ensure_resume(db, uj)
        if rv is None:
            _finish(db, att, "failed", "Could not generate a tailored resume (see Resume Library for the LaTeX error).")
            return att.status
        att.resume_version_id = rv.id
        db.commit()
        pdf = read_file(db.get(StoredFile, rv.pdf_file_id))
        facts = build_facts(db, att.user_id)
        bank = load_bank(db, att.user_id)
        user_answers = dict((att.user_input or {}).get("answers") or {})
        auto_consent = bool(rules.get("auto_consent", False)) or bool((att.user_input or {}).get("consent"))
        tmpdir = tempfile.mkdtemp(prefix="venator_")
        safe = re.sub(r"[^A-Za-z0-9]+", "_", facts.values.get("full_name") or "Resume").strip("_") or "Resume"
        resume_path = str(Path(tmpdir) / f"{safe}_Resume.pdf")
        Path(resume_path).write_bytes(pdf)

        with B.open_browser() as ctx:
            page = ctx.new_page()
            try:
                resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
            except Exception as e:  # noqa: BLE001
                _finish(db, att, "failed", f"Could not open application page: {e}")
                return att.status
            page.wait_for_timeout(2500)
            text = B.visible_text(page)
            if (resp is not None and resp.status in (404, 410)) or (B.EXPIRED_RX.search(text[:1500]) and not B.collect_fields(page)):
                job.link_status = "expired"
                job.is_active = False
                job.closed_at = utcnow()
                _finish(db, att, "failed", "The posting is closed or the link has expired.", page)
                log_activity("apply", "expired", f"Posting closed: {job.company_name} – {job.title}", user_id=att.user_id, level="warning")
                return att.status
            # open the form if it sits behind an Apply button
            fields = [f for f in B.collect_fields(page) if f["kind"] != "file" or True]
            if len([f for f in fields if f["kind"] in ("text", "file")]) < 2:
                btn = B.find_button(page, B.APPLY_OPEN_RX)
                if btn is not None:
                    btn.click()
                    page.wait_for_timeout(3000)
            used_all: list[dict] = []
            submitted = False
            for step in range(6):
                prev_used = list(used_all)
                used, missing = fill_form(page, facts, bank, job, resume_path, user_answers, auto_consent, att.log)
                if missing and rules.get("ai_answers", True):
                    ai = ai_answers([m for m in missing if m["kind"] in ("text", "textarea", "select", "radio", "combobox")], facts, job, db, att.user_id)
                    if ai:
                        ai_labels = set()
                        for m in missing:
                            if m["id"] in ai:
                                user_answers[m["label"]] = ai[m["id"]]
                                ai_labels.add(m["label"])
                        used, missing = fill_form(page, facts, bank, job, resume_path, user_answers, auto_consent, att.log)
                        used = [dict(u, source="ai") if u["label"] in ai_labels else u for u in used]
                used_all = prev_used + used
                if missing:
                    consent_only = all(m["kind"] == "consent" for m in missing)
                    att.answers = used_all
                    att.needs = {"type": "consent" if consent_only else "questions", "questions": missing, "url": url}
                    _log(att, f"Waiting for you: {len(missing)} question(s) need an answer")
                    _finish(db, att, "waiting_input", "", page)
                    notify(db, att.user_id, "action_needed", f"{job.company_name}: {len(missing)} question(s) need your answer",
                           "Answer once – your answers are remembered for future applications.", link=f"/actions?attempt={att.id}", severity="warning")
                    return att.status
                if att.mode in ("dry_run", "review"):
                    att.answers = used_all
                    if att.mode == "review":
                        att.needs = {"type": "review", "url": url}
                        _log(att, "Form filled – waiting for your approval to submit")
                        _finish(db, att, "needs_action", "", page)
                        notify(db, att.user_id, "action_needed", f"Review application: {job.company_name}", job.title, link=f"/actions?attempt={att.id}", severity="info")
                    else:
                        _log(att, "Dry run complete – form filled, nothing submitted")
                        _finish(db, att, "dry_run_ok", "", page)
                    return att.status
                cap = B.captcha_state(page)
                if cap in ("recaptcha-checkbox", "hcaptcha", "turnstile", "arkose", "recaptcha-challenge"):
                    _log(att, f"CAPTCHA shown ({cap}) – handing over to you")
                    res = live_session(page, att.id, f"{job.company_name} shows a CAPTCHA ({cap}). Please solve it, then press Done.", lambda: False)
                    db.refresh(att)
                    if res != "done":
                        att.needs = {"type": "assisted", "reason": "CAPTCHA was not completed in time.", "url": url}
                        _finish(db, att, "needs_action" if res == "timeout" else "cancelled", "CAPTCHA not completed", page)
                        return att.status
                nxt = B.find_button(page, B.SUBMIT_RX)
                is_submit = nxt is not None
                if nxt is None:
                    nxt = B.find_button(page, B.NEXT_RX)
                if nxt is None:
                    _finish(db, att, "failed", "Could not find the submit button on this page.", page)
                    return att.status
                before_url = page.url
                nxt.click()
                try:
                    page.wait_for_load_state("networkidle", timeout=20000)
                except Exception:  # noqa: BLE001
                    pass
                page.wait_for_timeout(2500)
                text = B.visible_text(page)
                if B.SUCCESS_RX.search(text):
                    att.confirmation_text = B.SUCCESS_RX.search(text).group(0)
                    submitted = True
                    break
                cap = B.captcha_state(page)
                if cap:
                    res = live_session(page, att.id, f"{job.company_name} asks for a CAPTCHA ({cap}) after submitting. Please complete it.",
                                       lambda: bool(B.SUCCESS_RX.search(B.visible_text(page))))
                    db.refresh(att)
                    text = B.visible_text(page)
                    if B.SUCCESS_RX.search(text):
                        att.confirmation_text = B.SUCCESS_RX.search(text).group(0)
                        submitted = True
                        break
                    if res != "done":
                        _finish(db, att, "needs_action", "CAPTCHA not completed", page)
                        return att.status
                if B.OTP_RX.search(text[:3000]) and any(f["kind"] == "text" for f in B.collect_fields(page)):
                    res = live_session(page, att.id, f"{job.company_name} sent you a verification code (check your e-mail/phone). Type it in the live view and press Done.",
                                       lambda: bool(B.SUCCESS_RX.search(B.visible_text(page))))
                    db.refresh(att)
                    if B.SUCCESS_RX.search(B.visible_text(page)):
                        submitted = True
                        att.confirmation_text = "Submitted after verification code"
                        break
                    if res != "done":
                        _finish(db, att, "needs_action", "Verification code not entered", page)
                        return att.status
                errs = B.invalid_fields(page)
                if is_submit and page.url == before_url and errs:
                    # validation errors: ask the user about the flagged fields
                    att.answers = used_all
                    att.needs = {"type": "questions", "questions": [{"id": f"err{i}", "label": e, "kind": "text"} for i, e in enumerate(errs)], "url": url,
                                 "note": "The form rejected some answers."}
                    _finish(db, att, "waiting_input", "Form validation errors: " + "; ".join(errs)[:500], page)
                    return att.status
                if is_submit and page.url != before_url and not errs:
                    # navigated away after submit without explicit message: treat as submitted, flag for review
                    att.confirmation_text = f"Redirected to {page.url[:200]} after submit (no explicit confirmation text)"
                    submitted = True
                    break
                if is_submit:
                    break
            att.answers = used_all
            if submitted:
                mark_applied(db, uj, "auto", rv.id, f"Submitted via {adapter}")
                _log(att, "Submitted ✔")
                _finish(db, att, "submitted", "", page)
                notify(db, att.user_id, "applied", f"Applied: {job.company_name}", f"{job.title} – resume '{rv.label}'", link=f"/tracker?job={uj.id}", severity="success")
                log_activity("apply", "submitted", f"Applied to {job.company_name} – {job.title} via {adapter}", user_id=att.user_id, data={"attempt_id": att.id, "user_job_id": uj.id})
            else:
                _finish(db, att, "failed", "Submitted the form but no confirmation was detected – please verify on the company site.", page)
                log_activity("apply", "unconfirmed", f"No confirmation from {job.company_name} – {job.title}", user_id=att.user_id, level="warning", data={"attempt_id": att.id})
            return att.status
    except Exception as e:  # noqa: BLE001
        log.exception("attempt %s crashed", attempt_id)
        db.rollback()
        att = db.get(ApplicationAttempt, attempt_id)
        if att:
            _log(att, f"Error: {e}")
            _finish(db, att, "failed", str(e))
            log_activity("apply", "error", f"Application attempt #{attempt_id} failed: {e}", user_id=att.user_id, level="error")
        return "failed"
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Choosing what to apply to
# ---------------------------------------------------------------------------
def eligible_for_auto(db: Session, user_id: int) -> list[UserJob]:
    auto = db.get(AutomationSettings, user_id)
    rules = (auto.apply_rules if auto else {}) or {}
    min_score = float(rules.get("min_score", 60))
    eligibility = set(rules.get("eligibility") or ["eligible", "likely"])
    job_types = set(rules.get("job_types") or [])
    only_whitelist = bool(rules.get("only_whitelist", False))
    max_age_days = int(rules.get("max_age_days", 21))
    q = (select(UserJob).join(Job, Job.id == UserJob.job_id).where(
        UserJob.user_id == user_id, UserJob.status.in_(["discovered", "shortlisted", "ready"]), UserJob.hidden.is_(False),
        UserJob.applied_at.is_(None), Job.is_active.is_(True), UserJob.score >= min_score, UserJob.eligibility.in_(list(eligibility)),
        UserJob.recommendation != "skip"))
    cands = db.scalars(q).all()
    lists = {cl.company_id: cl.list_type for cl in db.scalars(select(CompanyList).where(CompanyList.user_id == user_id)).all()}
    out = []
    now = utcnow()
    for uj in cands:
        j = uj.job
        lt = lists.get(j.company_id)
        if lt == "blacklist":
            continue
        if only_whitelist and lt != "whitelist":
            continue
        if job_types and j.job_type and j.job_type not in job_types:
            continue
        ref = j.posted_at or j.first_seen_at
        if ref and (now - ref).days > max_age_days:
            continue
        if j.deadline and j.deadline < now:
            continue
        exists = db.scalar(select(ApplicationAttempt.id).where(ApplicationAttempt.user_job_id == uj.id, ApplicationAttempt.status.in_(["queued", "running", "waiting_input", "needs_action", "submitted"])))
        if exists:
            continue
        adapter, _ = classify_target(resolve_apply_url(j))
        if not adapter:
            continue
        out.append(uj)
    out.sort(key=lambda u: (lists.get(u.job.company_id) != "whitelist", -(u.rank_score or 0)))
    return out


def queue_auto_applications(db: Session, user_id: int) -> int:
    """Create attempts for the best eligible jobs within today's remaining limit."""
    auto = db.get(AutomationSettings, user_id)
    if not auto or not auto.apply_enabled:
        return 0
    lim = limit_status(db, user_id)
    n = lim.remaining_today
    if n <= 0:
        return 0
    mode = auto.apply_mode if auto.apply_mode in ("auto", "review", "dry_run") else "review"
    from ..scheduler.queue import enqueue

    created = 0
    for uj in eligible_for_auto(db, user_id)[: n if mode == "auto" else min(n, 15)]:
        if already_applied(db, user_id, uj.job):
            continue
        att = ApplicationAttempt(user_id=user_id, user_job_id=uj.id, mode=mode, status="queued")
        db.add(att)
        uj.queued_for_apply = True
        if uj.status in ("discovered", "shortlisted"):
            db.add(StatusEvent(user_id=user_id, user_job_id=uj.id, from_status=uj.status, to_status="ready", reason="Queued for automatic application", source="auto"))
            uj.status = "ready"
        db.flush()
        enqueue(db, "apply", {"attempt_id": att.id}, user_id=user_id, priority=4, dedupe_key=f"apply:{att.id}")
        created += 1
    db.commit()
    if created:
        log_activity("apply", "queued", f"Queued {created} application(s) ({mode} mode); {lim.remaining_today - created if mode == 'auto' else lim.remaining_today} left today", user_id=user_id)
    return created


def create_attempt(db: Session, user_id: int, uj: UserJob, mode: str) -> ApplicationAttempt:
    from ..scheduler.queue import enqueue

    att = ApplicationAttempt(user_id=user_id, user_job_id=uj.id, mode=mode, status="queued")
    db.add(att)
    db.flush()
    enqueue(db, "apply", {"attempt_id": att.id}, user_id=user_id, priority=2, dedupe_key=f"apply:{att.id}")
    db.commit()
    return att


def resume_attempt_with_answers(db: Session, att: ApplicationAttempt, answers: dict[str, str], consent: bool, remember: bool = True) -> None:
    """User answered the pending questions: remember them and re-run the attempt."""
    from ..scheduler.queue import enqueue

    for q, a in answers.items():
        if remember and a not in (None, "") and not q.startswith("err"):
            remember_answer(db, att.user_id, q, str(a), "user")
    ui = dict(att.user_input or {})
    ui["answers"] = {**(ui.get("answers") or {}), **{k: v for k, v in answers.items() if v not in (None, "")}}
    if consent:
        ui["consent"] = True
    att.user_input = ui
    att.status = "queued"
    att.error = ""
    att.finished_at = None
    db.flush()
    enqueue(db, "apply", {"attempt_id": att.id}, user_id=att.user_id, priority=1, dedupe_key=f"apply:{att.id}:{int(time.time())}")
    db.commit()
