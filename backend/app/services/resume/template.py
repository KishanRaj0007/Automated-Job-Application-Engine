"""Template-preserving resume model.

`parse_template(tex)` turns a LaTeX resume (Jake's template or any variant
that uses \\section + entry macros + bullet macros) into a JSON structure:

    preamble    – kept byte-for-byte
    header      – kept byte-for-byte except contact values (substituted from profile)
    sections[]  – each with a mode:
        entries – heading macro + bullet list (Education, Experience, Projects …)
        list    – plain bullet list (Achievements, Certifications …)
        skills  – "\\textbf{Group}{: a, b, c}" lines
        static  – unknown content, re-emitted verbatim
    trailer     – \\end{document}

`render_document(structure, content)` re-emits the document with only the
selected entries/bullets/skills. Untouched entries are emitted from their raw
source (exact original formatting). Edited/new entries are rendered with the
pattern learned from the template's own first entry, so formatting always
comes from the user's template – never from us.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from ..parsing.fields import (
    CGPA_RX,
    EMAIL_RX,
    is_date_text,
    is_location_text,
    is_url_text,
    looks_like_degree,
    looks_like_institution,
    looks_like_role,
)
from ..skills.extract import extract_skills, split_skill_list
from .latex import (
    defined_macros,
    escape_latex,
    find_macro,
    is_escaped,
    latex_to_text,
    match_brace,
    plain,
    read_args,
    skip_ws,
    strip_comments,
    text_to_latex,
    url_display,
)

TEMPLATE_DIR = Path(__file__).resolve().parent.parent.parent / "templates"

SECTION_KINDS: list[tuple[str, str]] = [
    ("summary", r"summary|objective|about me|profile"),
    ("education", r"education|academic|qualification|scholastic"),
    ("internships", r"internship"),
    ("experience", r"experience|employment|work history|professional|career"),
    ("projects", r"project"),
    ("skills", r"skill|technolog|tools|competenc|expertise|tech stack"),
    ("certifications", r"certif|licen|courses?\b|training|moocs?"),
    ("achievements", r"achievement|award|honou?r|accomplishment|scholarship|recognition"),
    ("leadership", r"leadership|position|responsibilit|extra.?curricular|activit|volunteer|involvement|club"),
    ("publications", r"publication|paper|research|patent"),
    ("coursework", r"coursework|relevant course"),
]

# item kinds that may appear in a section kind (first = default kind for new items)
SECTION_ACCEPTS: dict[str, list[str]] = {
    "education": ["education"],
    "experience": ["experience", "internship"],
    "internships": ["internship"],
    "projects": ["project"],
    "certifications": ["certification"],
    "achievements": ["achievement"],
    "leadership": ["leadership"],
    "publications": ["publication"],
    "coursework": ["coursework"],
    "other": ["other"],
}

KNOWN_ENTRY_MACROS = {
    "resumeSubheading": 4, "resumeSubHeading": 4, "resumeSubSubheading": 2, "resumeProjectHeading": 2,
    "resumeEntry": 4, "cventry": 6, "resumeHeading": 4, "resumeSubheadingContinue": 2, "resumeTrioHeading": 3,
    "resumeQuadHeading": 4, "resumeQuadHeadingChild": 2, "resumeSectionType": 3,
}
BULLET_MACROS = {"resumeItem", "resumeSubItem", "resumeBullet", "cvitem", "resumeItemWithoutTitle"}
LIST_OPEN = {"resumeItemListStart", "resumeSubItemListStart", "resumeBulletListStart"}
LIST_CLOSE = {"resumeItemListEnd", "resumeSubItemListEnd", "resumeBulletListEnd"}
OUTER_OPEN = {"resumeSubHeadingListStart", "resumeHeadingListStart"}
FORMAT_MACROS = {
    "textbf", "textit", "emph", "underline", "textsc", "texttt", "textsf", "textrm", "small", "large", "Large",
    "normalsize", "footnotesize", "scriptsize", "textsl", "textmd", "textup", "mbox", "uline", "scshape",
}
SEPARATORS_RX = re.compile(r"(\$\s*\|\s*\$|\\textbar\{?\}?|\s\|\s|\\hfill|\s--\s|\s\\quad\s|\$\\cdot\$|\s·\s|\s•\s)")


def classify_section(title: str) -> str:
    t = title.lower()
    for kind, pat in SECTION_KINDS:
        if re.search(pat, t):
            return kind
    return "other"


def _sig(values: dict) -> str:
    return hashlib.sha1(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()[:16]


def field_signature(item: dict) -> str:
    """Signature of the fields that make up an entry heading."""
    return _sig({k: item.get(k) or "" for k in ("title", "organization", "location", "dates_text", "url")} | {"tech": list(item.get("tech") or [])})


# ---------------------------------------------------------------------------
# Slot analysis: find the "values" inside a macro argument
# ---------------------------------------------------------------------------

def _arg_slots(arg: str, offset: int = 0, wrapper: str = "plain") -> list[dict]:
    """Return value slots: [{start, end, text, wrapper}] with offsets into the arg."""
    slots: list[dict] = []
    i, n = 0, len(arg)
    run_start = 0

    def flush(a: int, b: int):
        seg = arg[a:b]
        if not seg.strip():
            return
        if is_date_text(plain(latex_to_text(seg.strip()))):
            _add_run(a, b, slots)  # keep "Aug. 2018 -- May 2021" as one value
            return
        # split plain runs on visual separators ($|$, |, --, \hfill …)
        pos = a
        for m in SEPARATORS_RX.finditer(seg):
            _add_run(a + (pos - a), a + m.start(), slots)
            pos = a + m.end()
        _add_run(pos, b, slots)

    def _add_run(a: int, b: int, out: list):
        seg = arg[a:b]
        stripped = seg.strip()
        if not stripped:
            return
        txt = latex_to_text(stripped)
        if not plain(txt) or re.fullmatch(r"[\W_]+", plain(txt)):
            return
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg) - len(seg.rstrip())
        out.append({"start": offset + a + lead, "end": offset + b - trail, "text": plain(txt), "wrapper": wrapper})

    while i < n:
        ch = arg[i]
        if ch == "\\" and i + 1 < n and arg[i + 1].isalpha():
            m = re.match(r"\\([A-Za-z]+)", arg[i:])
            name = m.group(1)
            j = i + m.end()
            if name == "href":
                r = read_args(arg, j, 2, allow_optional=False)
                if r:
                    flush(run_start, i)
                    # url slot
                    k = skip_ws(arg, j)
                    url_start = k + 1
                    url_end = match_brace(arg, k)
                    slots.append({"start": offset + url_start, "end": offset + url_end, "text": arg[url_start:url_end].strip(), "wrapper": "url"})
                    k2 = skip_ws(arg, url_end + 1)
                    e2 = match_brace(arg, k2)
                    slots.extend(_arg_slots(arg[k2 + 1:e2], offset + k2 + 1, "link"))
                    i = r[1]
                    run_start = i
                    continue
            if name in FORMAT_MACROS or name in ("textcolor",):
                k = skip_ws(arg, j)
                if name == "textcolor" and k < n and arg[k] == "{":
                    e = match_brace(arg, k)
                    k = skip_ws(arg, e + 1)
                if k < n and arg[k] == "{":
                    e = match_brace(arg, k)
                    if e > 0:
                        flush(run_start, i)
                        slots.extend(_arg_slots(arg[k + 1:e], offset + k + 1, name if name in ("textbf", "textit", "emph", "underline") else wrapper))
                        i = e + 1
                        run_start = i
                        continue
                # declaration form (\small, \bfseries) – not a value
                flush(run_start, i)
                i = j
                run_start = i
                continue
            if name in ("vspace", "hspace"):
                flush(run_start, i)
                r = read_args(arg, j, 1, allow_optional=False)
                i = r[1] if r else j
                run_start = i
                continue
            i = j
            continue
        if ch == "{" and not is_escaped(arg, i):
            e = match_brace(arg, i)
            if e > 0:
                flush(run_start, i)
                slots.extend(_arg_slots(arg[i + 1:e], offset + i + 1, wrapper))
                i = e + 1
                run_start = i
                continue
        i += 1
    flush(run_start, n)
    return slots


def _assign_fields(kind: str, slots: list[dict]) -> list[str]:
    """Return a field name for each slot."""
    fields: list[str | None] = [None] * len(slots)
    used: set[str] = set()

    def take(idx: int, name: str):
        fields[idx] = name
        used.add(name)

    for i, s in enumerate(slots):
        t = s["text"]
        if s["wrapper"] == "url" or is_url_text(t):
            if "url" not in used:
                take(i, "url")
            else:
                fields[i] = "skip_url"
    for i, s in enumerate(slots):
        if fields[i] is None and is_date_text(s["text"]) and "dates_text" not in used:
            take(i, "dates_text")
    for i, s in enumerate(slots):
        if fields[i] is None and is_location_text(s["text"]) and "location" not in used:
            take(i, "location")
    for i, s in enumerate(slots):
        if fields[i] is None and CGPA_RX.fullmatch(s["text"].strip()) and "gpa" not in used:
            take(i, "gpa")

    rest = [i for i in range(len(slots)) if fields[i] is None]
    if kind == "projects":
        for i in rest:
            s = slots[i]
            if "title" not in used and (s["wrapper"] in ("textbf", "link", "underline") or not any(slots[j]["wrapper"] == "textbf" for j in rest)):
                take(i, "title")
            elif "tech" not in used and ("," in s["text"] or len(extract_skills(s["text"])) >= 1):
                take(i, "tech")
        for i in rest:
            if fields[i] is None:
                if "title" not in used:
                    take(i, "title")
                elif "tech" not in used:
                    take(i, "tech")
    elif kind == "education":
        for i in rest:
            t = slots[i]["text"]
            if "title" not in used and looks_like_degree(t):
                take(i, "title")
            elif "organization" not in used and looks_like_institution(t):
                take(i, "organization")
        for i in rest:
            if fields[i] is None:
                if "organization" not in used:
                    take(i, "organization")
                elif "title" not in used:
                    take(i, "title")
    else:
        role_idx = [i for i in rest if looks_like_role(slots[i]["text"])]
        if role_idx:
            take(role_idx[0], "title")
        for i in rest:
            if fields[i] is None and "organization" not in used and slots[i]["wrapper"] != "emph":
                take(i, "organization")
        for i in rest:
            if fields[i] is None:
                if "title" not in used:
                    take(i, "title")
                elif "organization" not in used:
                    take(i, "organization")
                elif "tech" not in used and ("," in slots[i]["text"] or extract_skills(slots[i]["text"])):
                    take(i, "tech")
    extra = 0
    out = []
    for f in fields:
        if f is None:
            out.append(f"extra{extra}")
            extra += 1
        else:
            out.append(f)
    return out


def _slot_value(field: str, text: str) -> Any:
    if field == "tech":
        return [x for x in split_skill_list(text) if x]
    return text


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------

def parse_header(raw: str) -> tuple[str, dict]:
    """Return (pattern, fields) for the header block."""
    body = strip_comments(raw)
    fields: dict[str, str] = {}
    m = re.search(r"\\(?:Huge|huge|LARGE|Large)[^{}]*?(?:\\scshape|\\textbf|\\bfseries)?\s*([A-Za-z][A-Za-z .'\-]{2,60})", body)
    if not m:
        m = re.search(r"\\textbf\{([^{}\\]{3,60})\}", body)
    if m:
        fields["name"] = m.group(1).strip()
    em = EMAIL_RX.search(body)
    if em:
        fields["email"] = em.group(0)
    for url in re.findall(r"\\href\{([^}]+)\}", body):
        low = url.lower()
        if "linkedin" in low and "linkedin" not in fields:
            fields["linkedin"] = url
        elif "github" in low and "github" not in fields:
            fields["github"] = url
        elif not low.startswith("mailto") and not low.startswith("tel") and "linkedin" not in low and "github" not in low and "portfolio" not in fields:
            fields["portfolio"] = url
    text = latex_to_text(body)
    ph = re.search(r"(\+?\d[\d\s\-()]{8,16}\d)", text)
    if ph:
        fields["phone"] = ph.group(1).strip()

    pattern = raw
    # Replace exact values with placeholders (most specific first)
    repl: list[tuple[str, str]] = []
    for key in ("linkedin", "github", "portfolio"):
        if key in fields:
            url = fields[key]
            repl.append((url, f"@@{key}_url@@"))
            disp = url_display(url)
            if disp and disp != url:
                repl.append((disp, f"@@{key}_display@@"))
    if "email" in fields:
        repl.append((fields["email"], "@@email@@"))
    if "phone" in fields:
        repl.append((fields["phone"], "@@phone@@"))
    if "name" in fields:
        repl.append((fields["name"], "@@name@@"))
    for old, new in repl:
        if old and old in pattern:
            pattern = pattern.replace(old, new)
    return pattern, fields


JAKE_HEADER_PATTERN = (
    "\n%----------HEADING----------\n\\begin{center}\n"
    "    \\textbf{\\Huge \\scshape @@name@@} \\\\ \\vspace{1pt}\n"
    "    \\small @@contact_line@@\n"
    "\\end{center}\n\n"
)


def render_header(header: dict, profile: dict) -> str:
    pattern = header.get("pattern") or header.get("raw", "")
    orig = header.get("fields", {})
    if "@@contact_line@@" in pattern:
        parts = []
        if profile.get("phone"):
            parts.append(escape_latex(profile["phone"]))
        if profile.get("email"):
            e = profile["email"]
            parts.append(f"\\href{{mailto:{e}}}{{\\underline{{{escape_latex(e)}}}}}")
        if profile.get("location") and profile.get("show_location_in_header"):
            parts.append(escape_latex(profile["location"]))
        for key in ("linkedin", "github", "portfolio"):
            url = profile.get(key)
            if url:
                full = url if url.startswith("http") else "https://" + url
                parts.append(f"\\href{{{_url_escape(full)}}}{{\\underline{{{escape_latex(url_display(full))}}}}}")
        pattern = pattern.replace("@@contact_line@@", " $|$ \n    ".join(parts))
    out = pattern
    for key in ("name", "email", "phone"):
        val = profile.get(key) or orig.get(key, "")
        out = out.replace(f"@@{key}@@", escape_latex(val) if key != "email" else val)
    for key in ("linkedin", "github", "portfolio"):
        val = profile.get(key) or orig.get(key, "")
        full = val if (not val or val.startswith("http")) else "https://" + val
        out = out.replace(f"@@{key}_url@@", _url_escape(full)).replace(f"@@{key}_display@@", escape_latex(url_display(full)))
    return out


def _url_escape(url: str) -> str:
    return (url or "").replace("\\", "").replace("%", "\\%").replace("#", "\\#").replace("&", "\\&").replace("_", "\\_")


# ---------------------------------------------------------------------------
# Section parsing
# ---------------------------------------------------------------------------

def _line_lead(s: str, pos: int) -> str:
    """Whitespace from the previous newline to pos (the indentation)."""
    ls = s.rfind("\n", 0, pos)
    seg = s[ls + 1:pos]
    return "\n" + (seg if not seg.strip() else "")


def _find_entry_macros(body: str, macros: dict[str, int]) -> list[tuple[int, str, int]]:
    cands = {k: v for k, v in macros.items() if v >= 2 and k not in BULLET_MACROS}
    for k, v in KNOWN_ENTRY_MACROS.items():
        cands.setdefault(k, v)
    hits = []
    for name, nargs in cands.items():
        pos = 0
        while True:
            p = find_macro(body, name, pos)
            if p < 0:
                break
            hits.append((p, name, nargs))
            pos = p + 1
    hits.sort()
    # drop hits that are prefixes of others at the same pos
    out = []
    for h in hits:
        if out and out[-1][0] == h[0]:
            if len(h[1]) > len(out[-1][1]):
                out[-1] = h
            continue
        out.append(h)
    return out


def _find_bullets(s: str, bullet_macros: set[str]) -> list[dict]:
    """Find bullet macro calls (\\resumeItem{..}) in s."""
    res = []
    for name in bullet_macros:
        pos = 0
        while True:
            p = find_macro(s, name, pos)
            if p < 0:
                break
            j = p + len(name) + 1
            r = read_args(s, j, 1, allow_optional=False)
            if r:
                res.append({"start": p, "end": r[1], "macro": name, "arg": r[0][0]})
                pos = r[1]
            else:
                pos = p + 1
    res.sort(key=lambda b: b["start"])
    return res


def _find_items(s: str) -> list[dict]:
    """Plain \\item bullets inside an itemize: text runs until the next \\item / \\end."""
    res = []
    for m in re.finditer(r"\\item(?![A-Za-z])", s):
        line_start = s.rfind("\n", 0, m.start()) + 1
        if "%" in s[line_start:m.start()]:
            continue
        res.append(m.start())
    out = []
    for idx, p in enumerate(res):
        nxt = res[idx + 1] if idx + 1 < len(res) else len(s)
        endm = re.search(r"\\end\{itemize\}|\\resumeItemListEnd|\\resumeSubHeadingListEnd", s[p:nxt])
        end = p + endm.start() if endm else nxt
        seg = s[p:end].rstrip()
        content_start = p + len("\\item")
        k = skip_ws(s, content_start)
        if k < len(s) and s[k] == "[":
            e = match_brace(s, k, "[", "]")
            content_start = e + 1 if e > 0 else content_start
        out.append({"start": p, "end": p + len(seg), "macro": "item", "arg": s[content_start:p + len(seg)].strip()})
    return out


def _bullet_block_after(body: str, pos: int, bullet_macros: set[str]) -> dict | None:
    """If a bullet list starts at pos (after whitespace), parse it."""
    k = skip_ws(body, pos)
    m = re.match(r"\\([A-Za-z]+)(\{itemize\})?", body[k:])
    if not m:
        return None
    name = m.group(1)
    if name in LIST_OPEN:
        close_name = name.replace("Start", "End")
        endp = find_macro(body, close_name, k + len(name) + 1)
        if endp < 0:
            return None
        open_end = k + len(name) + 1
        close_end = endp + len(close_name) + 1
    elif name == "begin" and m.group(2):
        open_end = k + m.end()
        # optional [..]
        kk = skip_ws(body, open_end)
        if kk < len(body) and body[kk] == "[":
            e = match_brace(body, kk, "[", "]")
            open_end = e + 1
        depth, q = 1, open_end
        endp = -1
        for mm in re.finditer(r"\\(begin|end)\{itemize\}", body[open_end:]):
            depth += 1 if mm.group(1) == "begin" else -1
            if depth == 0:
                endp = open_end + mm.start()
                break
        if endp < 0:
            return None
        close_end = endp + len("\\end{itemize}")
        # absorb trailing \vspace{..}
        mv = re.match(r"\s*\\vspace\{[^}]*\}", body[close_end:])
        if mv:
            close_end += mv.end()
    else:
        return None
    inner = body[open_end:endp]
    bullets = _find_bullets(inner, bullet_macros) or _find_items(inner)
    return {
        "start": k, "open_end": open_end, "close_start": endp, "end": close_end,
        "open_raw": body[k:open_end], "close_raw": body[endp:close_end],
        "inner": inner, "bullets": bullets, "inner_offset": open_end,
    }


def _bullet_pattern(b: dict) -> str:
    if b["macro"] == "item":
        return "\\item @@text@@"
    return f"\\{b['macro']}{{@@text@@}}"


def _parse_skills(body: str) -> dict | None:
    lines = []
    bullet_wrapped = _find_bullets(body, BULLET_MACROS)
    if bullet_wrapped and all("\\textbf" in b["arg"] for b in bullet_wrapped):
        for b in bullet_wrapped:
            raw = body[b["start"]:b["end"]]
            arg = b["arg"]
            m = re.search(r"\\textbf\{", arg)
            e = match_brace(arg, m.end() - 1)
            group_raw = arg[m.end():e]
            items_raw = arg[e + 1:]
            lines.append(_skill_line(body, b["start"], b["end"], raw, group_raw, items_raw))
    else:
        for m in re.finditer(r"\\textbf\{", body):
            line_start = body.rfind("\n", 0, m.start()) + 1
            if "%" in body[line_start:m.start()]:
                continue
            gs = m.end() - 1
            ge = match_brace(body, gs)
            if ge < 0:
                continue
            group_raw = body[gs + 1:ge]
            k = skip_ws(body, ge + 1, comments=False)
            if k < len(body) and body[k] == "{":
                ie = match_brace(body, k)
                items_raw = body[k + 1:ie]
                end = ie + 1
            else:
                # until \\ or end of line or unbalanced }
                j = ge + 1
                depth = 0
                while j < len(body):
                    if body.startswith("\\\\", j) and depth == 0:
                        break
                    if body[j] == "\n" and depth == 0:
                        break
                    if body[j] == "{" and not is_escaped(body, j):
                        depth += 1
                    elif body[j] == "}" and not is_escaped(body, j):
                        if depth == 0:
                            break
                        depth -= 1
                    j += 1
                items_raw = body[ge + 1:j]
                end = j
            if not plain(latex_to_text(items_raw)).strip(" :"):
                continue
            lines.append(_skill_line(body, m.start(), end, body[m.start():end], group_raw, items_raw))
    if not lines:
        return None
    first = lines[0]
    sep = body[lines[0]["end"]:lines[1]["start"]] if len(lines) > 1 else " \\\\\n     "
    if "\\\\" not in sep and len(lines) > 1:
        # bullet-per-line style: separator is just whitespace
        pass
    return {
        "open": body[:first["start"]],
        "close": body[lines[-1]["end"]:],
        "separator": sep,
        "line_pattern": first["pattern"],
        "groups": [{"name": ln["group"], "items": ln["items"], "raw": ln["raw"]} for ln in lines],
    }


def _skill_line(body: str, start: int, end: int, raw: str, group_raw: str, items_raw: str) -> dict:
    group = plain(latex_to_text(group_raw)).strip().rstrip(":").strip()
    items_text = plain(latex_to_text(items_raw)).strip()
    items_text = re.sub(r"^[:\-–]\s*", "", items_text)
    items = split_skill_list(items_text)
    pattern = raw
    gi = pattern.find(group_raw)
    if gi >= 0:
        # keep a trailing colon inside the bold group if the template has one
        g_clean = group_raw.rstrip()
        colon = ""
        if g_clean.endswith(":"):
            colon = ":"
        pattern = pattern[:gi] + "@@group@@" + colon + pattern[gi + len(group_raw):]
    ii = pattern.rfind(items_raw) if items_raw else -1
    if ii >= 0:
        lead = re.match(r"^\s*[:\-–]?\s*", items_raw).group(0)
        tail = items_raw[len(items_raw.rstrip()):]
        pattern = pattern[:ii] + lead + "@@items@@" + tail + pattern[ii + len(items_raw):]
    return {"start": start, "end": end, "raw": raw, "group": group, "items": items, "pattern": pattern}


def _parse_section_body(title: str, kind: str, body: str, macros: dict[str, int], bullet_macros: set[str]) -> dict:
    sec: dict[str, Any] = {"title": title, "kind": kind}
    if kind == "skills":
        sk = _parse_skills(body)
        if sk:
            sec.update(mode="skills", **sk)
            return sec
    entries = _find_entry_macros(body, macros)
    if entries:
        items = []
        cursor_end = 0
        shapes: dict[str, dict] = {}
        for idx, (pos, name, nargs) in enumerate(entries):
            if pos < cursor_end:
                continue  # inside previous entry's bullet block
            r = read_args(body, pos + len(name) + 1, nargs)
            if not r:
                continue
            args, head_end = r
            head_raw = body[pos:head_end]
            block = _bullet_block_after(body, head_end, bullet_macros)
            end = block["end"] if block else head_end
            cursor_end = end
            item_kind = kind if kind != "other" else "other"
            # slot analysis per arg
            arg_slots = []
            # locate each arg's offset inside head_raw
            offsets = []
            j = len(name) + 1
            for a in args:
                k = skip_ws(head_raw, j)
                if head_raw[k] == "[":
                    e = match_brace(head_raw, k, "[", "]")
                    k = skip_ws(head_raw, e + 1)
                offsets.append(k + 1)
                j = match_brace(head_raw, k) + 1
            flat = []
            for ai, a in enumerate(args):
                for sl in _arg_slots(a):
                    sl["arg"] = ai
                    flat.append(sl)
            fields = _assign_fields(item_kind, flat)
            values: dict[str, Any] = {}
            for sl, f in zip(flat, fields):
                if f.startswith("skip"):
                    continue
                values[f] = _slot_value(f, sl["text"]) if f not in values else values[f]
            if name not in shapes:
                # build the head pattern from this (first) entry of this macro
                pat = head_raw
                repls = []
                for sl, f in zip(flat, fields):
                    if f.startswith("skip"):
                        continue
                    a_off = offsets[sl["arg"]]
                    repls.append((a_off + sl["start"], a_off + sl["end"], f"@@{f}@@"))
                for s0, e0, ph in sorted(repls, reverse=True):
                    pat = pat[:s0] + ph + pat[e0:]
                bshape = None
                if block:
                    bl = block["bullets"]
                    first_b = bl[0] if bl else None
                    bshape = {
                        "open": _line_lead(body, block["start"]) + block["open_raw"],
                        "close": _line_lead(body, block["close_start"]) + block["close_raw"],
                        "lead": _line_lead(block["inner"], first_b["start"]) if first_b else "\n        ",
                        "pattern": _bullet_pattern(first_b) if first_b else "\\resumeItem{@@text@@}",
                    }
                shapes[name] = {"macro": name, "nargs": nargs, "head_pattern": pat, "lead": _line_lead(body, pos), "bullets": bshape, "fields": [f for f in fields if not f.startswith("skip")]}
            bullets = []
            block_raw = None
            if block:
                prev = block["open_end"] - block["inner_offset"]
                for b in block["bullets"]:
                    raw_b = block["inner"][b["start"]:b["end"]]
                    gap = block["inner"][prev:b["start"]]
                    bullets.append({"latex": raw_b, "text": latex_to_text(b["arg"]), "lead": gap if not gap.strip() else _line_lead(block["inner"], b["start"])})
                    prev = b["end"]
                tail = block["inner"][prev:]
                block_raw = {
                    "open": body[head_end:block["open_end"]] if not body[head_end:block["start"]].strip() else _line_lead(body, block["start"]) + block["open_raw"],
                    "close": (tail if not tail.strip() else "\n") + block["close_raw"],
                }
            prev_end = items[-1]["_end"] if items else None
            gap_before = body[prev_end:pos] if prev_end is not None else ""
            items.append({
                "macro": name,
                "head_raw": head_raw,
                "fields": values,
                "bullets": bullets,
                "has_block": bool(block),
                "lead": gap_before if (prev_end is not None and not gap_before.strip()) else _line_lead(body, pos),
                "block": block_raw,
                "_end": end,
            })
        if items:
            first_pos = entries[0][0]
            last_end = cursor_end
            for it in items:
                it.pop("_end", None)
            # section open (without the whitespace that leads into the first entry)
            open_raw = body[:first_pos]
            stripped = open_raw.rstrip(" \t\n")
            items[0]["lead"] = open_raw[len(stripped):] or items[0]["lead"]
            open_raw = stripped
            sec.update(
                mode="entries",
                open=open_raw,
                close=body[last_end:],
                shapes=shapes,
                default_macro=items[0]["macro"],
                items=items,
            )
            return sec
    bl = _find_bullets(body, bullet_macros)
    if not bl:
        bl = _find_items(body) if kind not in ("summary",) else []
    if bl:
        first, last = bl[0], bl[-1]
        sec.update(
            mode="list",
            open=body[:first["start"]].rstrip(" \t").rstrip("\n") if body[:first["start"]].strip() else body[:first["start"]].rstrip(" \t"),
            close=body[last["end"]:],
            lead=_line_lead(body, first["start"]),
            pattern=_bullet_pattern(first),
            items=[{"latex": body[b["start"]:b["end"]], "text": latex_to_text(b["arg"])} for b in bl],
        )
        if sec["open"] and not sec["open"].endswith("\n") and sec["lead"].startswith("\n"):
            pass
        return sec
    if kind == "skills":
        pass
    sec.update(mode="static", raw=body)
    return sec


def normalize_newlines(tex: str) -> str:
    """Files saved on Windows use CRLF; keep LaTeX text free of stray "\r"."""
    return tex.replace("\r\n", "\n").replace("\r", "\n")


def parse_template(tex: str) -> dict:
    """Parse a LaTeX resume into a template structure (see module doc)."""
    tex = normalize_newlines(tex)
    if "\\begin{document}" not in tex:
        raise ValueError("Not a complete LaTeX document (missing \\begin{document}).")
    b = tex.index("\\begin{document}") + len("\\begin{document}")
    preamble = tex[:b]
    rest = tex[b:]
    end_idx = rest.rfind("\\end{document}")
    trailer = rest[end_idx:] if end_idx >= 0 else "\n\\end{document}\n"
    body = rest[:end_idx] if end_idx >= 0 else rest
    macros = defined_macros(preamble)
    bullet_macros = {m for m in BULLET_MACROS} | {k for k, v in macros.items() if v == 1 and re.search(r"item|bullet|point", k, re.I)}

    sec_rx = re.compile(r"\\section\*?\s*\{")
    positions = []
    for m in sec_rx.finditer(body):
        line_start = body.rfind("\n", 0, m.start()) + 1
        if "%" in body[line_start:m.start()]:
            continue
        positions.append(m.start())
    if not positions:
        return {
            "version": 1, "preamble": preamble, "header": {"raw": body, "pattern": body, "fields": {}},
            "sections": [], "trailer": trailer, "macros": macros, "warnings": ["No \\section commands found – the template will be reproduced as-is (no tailoring possible)."],
        }
    header_raw = body[:positions[0]]
    # move trailing comment lines (e.g. "%-----EDUCATION-----") into the first section's prefix
    header_raw, first_prefix = _split_trailing_comments(header_raw)
    pattern, hfields = parse_header(header_raw)
    sections = []
    for idx, p in enumerate(positions):
        nxt = positions[idx + 1] if idx + 1 < len(positions) else len(body)
        chunk = body[p:nxt]
        ob = chunk.index("{")
        cb = match_brace(chunk, ob)
        command = chunk[:cb + 1]
        title = plain(latex_to_text(chunk[ob + 1:cb]))
        sec_body = chunk[cb + 1:]
        sec_body, next_prefix = _split_trailing_comments(sec_body)
        kind = classify_section(title)
        sec = _parse_section_body(title, kind, sec_body, macros, bullet_macros)
        sec["command"] = command
        sec["prefix"] = first_prefix if idx == 0 else sections[-1].pop("_next_prefix", "")
        sec["_next_prefix"] = next_prefix
        sections.append(sec)
    trailing = sections[-1].pop("_next_prefix", "") if sections else ""
    for s in sections:
        s.pop("_next_prefix", None)
    return {
        "version": 1,
        "preamble": preamble,
        "header": {"raw": header_raw, "pattern": pattern, "fields": hfields},
        "sections": sections,
        "trailer": trailing + trailer,
        "macros": macros,
        "warnings": [f"Section '{s['title']}' could not be parsed and will be kept verbatim." for s in sections if s["mode"] == "static" and s["kind"] not in ("summary",)],
    }


def _split_trailing_comments(s: str) -> tuple[str, str]:
    """Split off trailing comment-only / blank lines (they visually belong to the next section)."""
    lines = s.split("\n")
    k = len(lines)
    while k > 0 and (lines[k - 1].strip() == "" or lines[k - 1].strip().startswith("%")):
        k -= 1
    if k == len(lines):
        return s, ""
    head = "\n".join(lines[:k])
    tail = "\n".join(lines[k:])
    # keep blank lines with the head so spacing is preserved, comments go to the next section
    first_comment = next((i for i in range(k, len(lines)) if lines[i].strip().startswith("%")), None)
    if first_comment is None:
        return s, ""
    head = "\n".join(lines[:first_comment]) + "\n"
    tail = "\n".join(lines[first_comment:])
    return head, tail


# ---------------------------------------------------------------------------
# Default (Jake's) template
# ---------------------------------------------------------------------------
JAKE_EXTRA_SECTIONS = {
    "certifications": "\n%-----------CERTIFICATIONS-----------\n\\section{Certifications}\n  \\resumeItemListStart\n    \\resumeItem{Placeholder}\n  \\resumeItemListEnd\n\n",
    "achievements": "\n%-----------ACHIEVEMENTS-----------\n\\section{Achievements}\n  \\resumeItemListStart\n    \\resumeItem{Placeholder}\n  \\resumeItemListEnd\n\n",
    "leadership": "\n%-----------LEADERSHIP-----------\n\\section{Leadership \\& Activities}\n  \\resumeItemListStart\n    \\resumeItem{Placeholder}\n  \\resumeItemListEnd\n\n",
}


def jakes_source() -> str:
    return normalize_newlines((TEMPLATE_DIR / "jakes_resume.tex").read_text())


def default_structure() -> dict:
    """Jake's template with a profile-driven header and optional list sections
    (Certifications / Achievements / Leadership) in Jake's own bullet style."""
    tex = jakes_source()
    marker = "%\n%-----------PROGRAMMING SKILLS"
    extras = "".join(JAKE_EXTRA_SECTIONS.values())
    tex = tex.replace(marker, extras + marker) if marker in tex else tex
    st = parse_template(tex)
    st["header"] = {"raw": JAKE_HEADER_PATTERN, "pattern": JAKE_HEADER_PATTERN, "fields": {}}
    # The sample entries in Jake's file are only used to learn the patterns.
    for s in st["sections"]:
        s["sample"] = True
        if s["mode"] == "entries":
            s["items"] = []
        elif s["mode"] == "list":
            s["items"] = []
        elif s["mode"] == "skills":
            s["groups"] = [{"name": g["name"], "items": [], "raw": ""} for g in s["groups"]]
    # Reorder: Education, Experience, Projects, Technical Skills, Certifications, Achievements, Leadership
    order = ["education", "experience", "projects", "skills", "certifications", "achievements", "leadership"]
    st["sections"].sort(key=lambda s: order.index(s["kind"]) if s["kind"] in order else 99)
    # prefixes (comment banners) must follow their section after reordering
    st["default"] = True
    return st


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _fill(pattern: str, values: dict) -> str:
    def rep(m):
        key = m.group(1)
        v = values.get(key, "")
        if key == "url":
            return _url_escape(v)
        if key == "tech":
            return escape_latex(", ".join(v) if isinstance(v, list) else str(v or ""))
        return text_to_latex(str(v or "")) if key not in ("dates_text",) else escape_latex(str(v or ""))
    return re.sub(r"@@([A-Za-z0-9_]+)@@", rep, pattern)


def render_entry(section: dict, entry: dict) -> str:
    """entry: {macro?, head_raw?, sig?, fields{}, bullets[{text, latex?, orig_text?}]}"""
    shapes = section.get("shapes") or {}
    macro = entry.get("macro") if entry.get("macro") in shapes else section.get("default_macro")
    shape = shapes.get(macro) or next(iter(shapes.values()))
    lead = entry.get("lead") or shape.get("lead") or "\n    "
    if entry.get("head_raw") and entry.get("sig") and entry.get("sig") == entry.get("current_sig"):
        head = entry["head_raw"]
    else:
        vals = dict(entry.get("fields") or {})
        head = _fill(shape["head_pattern"], vals)
    out = lead + head
    bullets = entry.get("bullets") or []
    bshape = shape.get("bullets")
    if bullets:
        if not bshape:
            bshape = {"open": "\n      \\resumeItemListStart", "close": "\n      \\resumeItemListEnd", "lead": "\n        ", "pattern": "\\resumeItem{@@text@@}"}
        blk = entry.get("block") or {}
        out += blk.get("open") or bshape["open"]
        for b in bullets:
            out += (b.get("lead") or bshape["lead"]) + render_bullet(bshape["pattern"], b)
        out += blk.get("close") or bshape["close"]
    return out


def render_bullet(pattern: str, b: dict) -> str:
    if b.get("latex") and (b.get("orig_text") is None or b.get("orig_text") == b.get("text")):
        return b["latex"]
    return pattern.replace("@@text@@", text_to_latex(b.get("text", "")))


def render_section(section: dict, content: Any) -> str:
    """content: list of entries / bullets, or list of skill groups; None -> skip section."""
    mode = section["mode"]
    prefix = section.get("prefix", "")
    if mode == "static":
        return prefix + section["command"] + section["raw"]
    if not content:
        return ""  # nothing selected -> omit the whole section (never print an empty heading)
    if mode == "entries":
        body = section["open"]
        for e in content:
            body += render_entry(section, e)
        close = section["close"]
        if not close.startswith("\n"):
            close = "\n" + close.lstrip(" \t")
        return prefix + section["command"] + body + close
    if mode == "list":
        body = section["open"]
        for b in content:
            body += section["lead"] + render_bullet(section["pattern"], b)
        close = section["close"]
        if not close.startswith("\n"):
            close = "\n" + close.lstrip(" \t")
        return prefix + section["command"] + body + close
    if mode == "skills":
        lines = []
        for g in content:
            items = g.get("items") or []
            if not items:
                continue
            if g.get("raw") and g.get("unchanged"):
                lines.append(g["raw"])
            else:
                lines.append(
                    section["line_pattern"]
                    .replace("@@group@@", escape_latex(g["name"]))
                    .replace("@@items@@", escape_latex(", ".join(items)))
                )
        if not lines:
            return ""
        sep = section.get("separator") or " \\\\\n     "
        return prefix + section["command"] + section["open"] + sep.join(lines) + section["close"]
    return ""


def render_document(structure: dict, profile: dict, sections_content: list[Any]) -> str:
    out = structure["preamble"]
    out += render_header(structure["header"], profile)
    for sec, content in zip(structure["sections"], sections_content):
        out += render_section(sec, content)
    trailer = structure.get("trailer", "\\end{document}\n")
    if not out.endswith("\n"):
        out += "\n"
    return out + trailer.lstrip("\n") if trailer.lstrip().startswith("\\end") else out + trailer


def template_items(structure: dict) -> list[dict]:
    """Flatten the template's own content into career-bank items (for import)."""
    out = []
    order = 0
    for si, sec in enumerate(structure.get("sections", [])):
        if sec.get("sample"):
            continue
        kind = sec["kind"]
        accepts = SECTION_ACCEPTS.get(kind, ["other"])
        if sec["mode"] == "entries":
            for it in sec["items"]:
                f = it["fields"]
                item_kind = accepts[0]
                if kind == "experience" and re.search(r"\bintern", (f.get("title", "") + " " + f.get("organization", "")), re.I):
                    item_kind = "internship"
                item = {
                    "kind": item_kind,
                    "section": sec["title"],
                    "title": f.get("title", ""),
                    "organization": f.get("organization", ""),
                    "location": f.get("location", ""),
                    "dates_text": f.get("dates_text", ""),
                    "url": f.get("url", ""),
                    "tech": f.get("tech", []) if isinstance(f.get("tech"), list) else [],
                    "details": {k: v for k, v in f.items() if k.startswith("extra") or k == "gpa"},
                    "bullets": [{"text": b["text"], "latex": b["latex"], "orig_text": b["text"]} for b in it["bullets"]],
                    "sort_order": order,
                }
                item["template_ref"] = {"macro": it["macro"], "head_raw": it["head_raw"], "sig": field_signature(item), "section": sec["title"], "lead": it.get("lead"), "block": it.get("block")}
                for b, src in zip(item["bullets"], it["bullets"]):
                    b["lead"] = src.get("lead")
                out.append(item)
                order += 1
        elif sec["mode"] == "list":
            for b in sec["items"]:
                out.append({
                    "kind": accepts[0], "section": sec["title"], "title": plain(b["text"])[:300],
                    "bullets": [], "details": {"text": b["text"]},
                    "template_ref": {"latex": b["latex"], "orig_text": b["text"], "section": sec["title"]},
                    "sort_order": order,
                })
                order += 1
    return out


def template_skills(structure: dict) -> list[dict]:
    out = []
    for sec in structure.get("sections", []):
        if sec["mode"] == "skills" and not sec.get("sample"):
            for g in sec["groups"]:
                for i, s in enumerate(g["items"]):
                    out.append({"name": s, "group": g["name"], "sort_order": i})
    return out
