"""Low-level browser helpers: launching Chromium, discovering form fields, filling
them, detecting CAPTCHAs / OTP prompts / confirmations.

Nothing here solves or bypasses CAPTCHAs: when a challenge is shown the engine
hands the live page to the user (see engine.live_session)."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager

from ...config import settings

FIELD_JS = r"""
() => {
  const vis = (el) => {
    if (!el) return false;
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    return (r.width > 0 && r.height > 0) || el.type === 'file' || el.type === 'radio' || el.type === 'checkbox';
  };
  const clean = (t) => (t || '').replace(/\s+/g, ' ').trim();
  const textOf = (el) => clean(el ? (el.innerText || el.textContent || '') : '');
  const labelFor = (el) => {
    let parts = [];
    if (el.labels && el.labels.length) parts = Array.from(el.labels).map(textOf);
    if (!parts.join('') && el.getAttribute('aria-labelledby')) {
      parts = el.getAttribute('aria-labelledby').split(/\s+/).map(id => textOf(document.getElementById(id)));
    }
    if (!parts.join('') && el.getAttribute('aria-label')) parts = [el.getAttribute('aria-label')];
    if (!parts.join('')) { const l = el.closest('label'); if (l) parts = [textOf(l)]; }
    if (!parts.join('')) {
      // nearest preceding text block within the same field container
      let node = el, depth = 0;
      while (node && depth < 4 && !parts.join('')) {
        let sib = node.previousElementSibling;
        while (sib && !parts.join('')) {
          const t = textOf(sib);
          if (t && t.length < 300) parts = [t];
          sib = sib.previousElementSibling;
        }
        node = node.parentElement; depth++;
      }
    }
    if (!parts.join('') && el.placeholder) parts = [el.placeholder];
    if (!parts.join('') && el.name) parts = [el.name.replace(/[_\-\[\]]+/g, ' ')];
    return clean(parts.join(' ')).slice(0, 500);
  };
  const groupLabel = (inputs) => {
    // container holding every option; its legend / heading text minus option labels
    let c = inputs[0].parentElement;
    while (c && !inputs.every(i => c.contains(i))) c = c.parentElement;
    for (let k = 0; c && k < 3; k++) {
      const lg = c.querySelector('legend, [class*="label"]:not(label), [class*="question-title"], [class*="Label"]');
      let t = '';
      if (c.tagName === 'FIELDSET' && c.querySelector('legend')) t = textOf(c.querySelector('legend'));
      else if (lg && !inputs.some(i => lg.contains(i))) t = textOf(lg);
      if (!t) {
        let full = textOf(c);
        inputs.forEach(i => { const l = labelFor(i); if (l) full = full.replace(l, ''); });
        t = clean(full);
      }
      if (t) return t.slice(0, 500);
      c = c.parentElement;
    }
    return '';
  };
  const isReq = (el, label) => !!(el.required || el.getAttribute('aria-required') === 'true' || /[*✱]\s*$|\*|\(required\)|✱/.test(label || ''));
  const out = [];
  let n = 0;
  const seenGroups = new Set();
  const els = Array.from(document.querySelectorAll('input, textarea, select, [role="combobox"]'));
  for (const el of els) {
    const type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search'].includes(type)) continue;
    if (el.disabled || el.readOnly && type !== 'file' && el.getAttribute('role') !== 'combobox') continue;
    if (!vis(el) && type !== 'file') continue;
    if (el.closest('[aria-hidden="true"]') && type !== 'file') continue;
    if (type === 'radio' || type === 'checkbox') {
      const name = el.name || el.id;
      const group = Array.from(document.querySelectorAll(`input[type="${type}"]`)).filter(i => (i.name || i.id) === name && vis(i));
      if (type === 'checkbox' && group.length <= 1) {
        const id = 'v' + (n++); el.setAttribute('data-venator-id', id);
        const label = labelFor(el);
        out.push({id, kind: 'checkbox', label, required: isReq(el, label), checked: el.checked, name: el.name || ''});
        continue;
      }
      if (seenGroups.has(type + name)) continue;
      seenGroups.add(type + name);
      const opts = group.map(i => { const oid = 'v' + (n++); i.setAttribute('data-venator-id', oid); return {id: oid, label: labelFor(i) || i.value, value: i.value, checked: i.checked}; });
      const glabel = groupLabel(group);
      out.push({id: opts[0].id, kind: type === 'radio' ? 'radio' : 'checkgroup', label: glabel, required: group.some(i => i.required) || /[*✱]/.test(glabel), options: opts, name});
      continue;
    }
    const id = 'v' + (n++); el.setAttribute('data-venator-id', id);
    const label = labelFor(el);
    const f = {id, kind: 'text', type, label, required: isReq(el, label), value: el.value || '', name: el.name || '', autocomplete: el.getAttribute('autocomplete') || ''};
    if (el.tagName === 'SELECT') { f.kind = 'select'; f.options = Array.from(el.options).map(o => clean(o.textContent)); f.value = el.selectedIndex > 0 ? clean(el.options[el.selectedIndex].textContent) : ''; }
    else if (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') === 'list') { f.kind = 'combobox'; }
    else if (type === 'file') { f.kind = 'file'; f.accept = el.accept || ''; f.label = label || 'file'; }
    else if (el.tagName === 'TEXTAREA') { f.kind = 'textarea'; }
    out.push(f);
  }
  return out;
}
"""

CAPTCHA_JS = r"""
() => {
  const vis = (el) => { const r = el.getBoundingClientRect(); const st = getComputedStyle(el); return r.width > 30 && r.height > 30 && st.visibility !== 'hidden' && st.display !== 'none' && st.opacity !== '0'; };
  const frames = Array.from(document.querySelectorAll('iframe'));
  for (const f of frames) {
    const src = (f.src || '') + ' ' + (f.title || '');
    if (/recaptcha\/(api2|enterprise)\/anchor/.test(src) && vis(f)) return 'recaptcha-checkbox';
    if (/recaptcha\/(api2|enterprise)\/bframe/.test(src) && vis(f) && f.getBoundingClientRect().height > 200) return 'recaptcha-challenge';
    if (/hcaptcha\.com/.test(src) && vis(f)) return 'hcaptcha';
    if (/challenges\.cloudflare\.com/.test(src) && vis(f)) return 'turnstile';
    if (/arkoselabs|funcaptcha/.test(src) && vis(f)) return 'arkose';
  }
  if (document.querySelector('.g-recaptcha:not([data-size="invisible"])') && vis(document.querySelector('.g-recaptcha'))) return 'recaptcha-checkbox';
  return '';
}
"""

SUCCESS_RX = re.compile(
    r"thank(s| you) for (your )?(applying|application|interest|submitting)|application (has been |was )?(received|submitted|sent|complete)|"
    r"we('ve| have) received your application|successfully (submitted|applied)|your application is (in|on its way)|application submitted",
    re.I,
)
EXPIRED_RX = re.compile(
    r"no longer (accepting|available|open)|position (has been )?(filled|closed)|job (posting )?(not found|has expired|is closed|no longer)|"
    r"this job (is|has) (closed|expired)|page not found|404|couldn.t find (that|the) (job|page)",
    re.I,
)
OTP_RX = re.compile(r"verification code|one[- ]time (pass)?code|enter (the )?code|security code|we (sent|emailed) (you )?a code|\botp\b", re.I)
SUBMIT_RX = re.compile(r"^(submit( application| my application)?|apply( now)?|send( application)?|complete application|finish)$", re.I)
NEXT_RX = re.compile(r"^(next|continue|save (and|&) continue|proceed|review)( step)?$", re.I)
APPLY_OPEN_RX = re.compile(r"^(apply( for this job| now| to this job)?|i.m interested|start application)$", re.I)


def chromium_executable() -> str | None:
    if settings.chromium_path and os.path.exists(settings.chromium_path):
        return settings.chromium_path
    for p in ("/opt/pw-browsers/chromium", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
        if os.path.exists(p) and os.path.isfile(p):
            return p
    return None


def browser_available() -> tuple[bool, str]:
    try:
        import playwright  # noqa: F401
    except ImportError:
        return False, "playwright is not installed"
    return True, ""


@contextmanager
def open_browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        kwargs = {"headless": settings.browser_headless, "args": ["--no-sandbox", "--disable-dev-shm-usage"]}
        exe = chromium_executable()
        if exe:
            kwargs["executable_path"] = exe
        browser = pw.chromium.launch(**kwargs)
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="en-US", timezone_id="Asia/Kolkata", accept_downloads=False)
        ctx.set_default_timeout(15000)
        try:
            yield ctx
        finally:
            try:
                ctx.close()
            finally:
                browser.close()


def collect_fields(page) -> list[dict]:
    try:
        return page.evaluate(FIELD_JS)
    except Exception:  # noqa: BLE001
        return []


def captcha_state(page) -> str:
    try:
        return page.evaluate(CAPTCHA_JS) or ""
    except Exception:  # noqa: BLE001
        return ""


def visible_text(page, limit: int = 6000) -> str:
    try:
        return (page.inner_text("body", timeout=5000) or "")[:limit]
    except Exception:  # noqa: BLE001
        return ""


def loc(page, fid: str):
    return page.locator(f'[data-venator-id="{fid}"]')


def find_button(page, rx: re.Pattern):
    for sel in ("button", "input[type=submit]", "a[role=button]", "[role=button]", "a"):
        try:
            items = page.locator(sel)
            count = min(items.count(), 60)
        except Exception:  # noqa: BLE001
            continue
        for i in range(count):
            b = items.nth(i)
            try:
                if not b.is_visible():
                    continue
                t = (b.inner_text(timeout=1000) or b.get_attribute("value") or "").strip()
            except Exception:  # noqa: BLE001
                continue
            if t and rx.match(re.sub(r"\s+", " ", t)):
                return b
    return None


def invalid_fields(page) -> list[str]:
    try:
        return page.evaluate(r"""() => Array.from(document.querySelectorAll('[aria-invalid="true"], .error:not(:empty), .field-error, [class*="error-message"], [class*="errorMessage"]'))
          .filter(e => e.offsetParent !== null).map(e => (e.innerText || e.getAttribute('aria-label') || e.name || '').trim()).filter(Boolean).slice(0, 12)""")
    except Exception:  # noqa: BLE001
        return []
