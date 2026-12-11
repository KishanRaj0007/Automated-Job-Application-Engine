"""Brace-aware LaTeX helpers + text <-> LaTeX conversion.

The resume engine never "re-styles" a resume. It parses the user's template,
keeps the preamble/macros/header byte-for-byte and only selects, removes and
re-orders the content blocks (entries / bullets / skills) that the template
already defines.
"""
from __future__ import annotations

import re
import unicodedata

# ---------------------------------------------------------------------------
# Low level scanning
# ---------------------------------------------------------------------------


def is_escaped(s: str, i: int) -> bool:
    """True if s[i] is preceded by an odd number of backslashes."""
    n = 0
    j = i - 1
    while j >= 0 and s[j] == "\\":
        n += 1
        j -= 1
    return n % 2 == 1


def strip_comments(s: str) -> str:
    out_lines = []
    for line in s.split("\n"):
        idx = None
        for i, ch in enumerate(line):
            if ch == "%" and not is_escaped(line, i):
                idx = i
                break
        out_lines.append(line if idx is None else line[:idx])
    return "\n".join(out_lines)


def skip_ws(s: str, i: int, comments: bool = True) -> int:
    n = len(s)
    while i < n:
        if s[i] in " \t\r\n":
            i += 1
        elif comments and s[i] == "%" and not is_escaped(s, i):
            while i < n and s[i] != "\n":
                i += 1
        else:
            break
    return i


def match_brace(s: str, i: int, open_ch: str = "{", close_ch: str = "}") -> int:
    """s[i] must be open_ch; returns index of the matching close_ch (or -1)."""
    depth = 0
    n = len(s)
    j = i
    while j < n:
        ch = s[j]
        if ch == "%" and not is_escaped(s, j):
            while j < n and s[j] != "\n":
                j += 1
            continue
        if ch == open_ch and not is_escaped(s, j):
            depth += 1
        elif ch == close_ch and not is_escaped(s, j):
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return -1


def read_args(s: str, i: int, nargs: int, allow_optional: bool = True) -> tuple[list[str], int] | None:
    """Read `nargs` mandatory {} arguments starting at i (whitespace/comments
    allowed between them). Returns (args, end_index_exclusive)."""
    args: list[str] = []
    j = i
    while len(args) < nargs:
        k = skip_ws(s, j)
        if k < len(s) and s[k] == "[" and allow_optional and not args:
            e = match_brace(s, k, "[", "]")
            if e < 0:
                return None
            j = e + 1
            continue
        if k >= len(s) or s[k] != "{":
            return None
        e = match_brace(s, k)
        if e < 0:
            return None
        args.append(s[k + 1:e])
        j = e + 1
    return args, j


_MACRO_RX = re.compile(r"\\([A-Za-z@]+)\*?")


def find_macro(s: str, name: str, start: int = 0) -> int:
    rx = re.compile(r"\\" + re.escape(name) + r"(?![A-Za-z@])")
    pos = start
    while True:
        m = rx.search(s, pos)
        if not m:
            return -1
        # ignore occurrences in comments
        line_start = s.rfind("\n", 0, m.start()) + 1
        pre = s[line_start:m.start()]
        if any(ch == "%" and not is_escaped(pre, k) for k, ch in enumerate(pre)):
            pos = m.end()
            continue
        return m.start()


def defined_macros(preamble: str) -> dict[str, int]:
    """Macros defined via \\newcommand / \\renewcommand / \\def -> number of args."""
    out: dict[str, int] = {}
    pre = strip_comments(preamble)
    for m in re.finditer(r"\\(?:re)?newcommand\*?\s*\{?\\([A-Za-z@]+)\}?\s*(?:\[(\d)\])?", pre):
        out[m.group(1)] = int(m.group(2) or 0)
    for m in re.finditer(r"\\def\\([A-Za-z@]+)((?:#\d)*)", pre):
        out[m.group(1)] = len(m.group(2)) // 2
    return out


# ---------------------------------------------------------------------------
# LaTeX -> readable text (light markdown: **bold**, *italic*, [text](url))
# ---------------------------------------------------------------------------
_SIMPLE_SYMBOLS = {
    r"\&": "&", r"\%": "%", r"\$": "$", r"\#": "#", r"\_": "_", r"\{": "{", r"\}": "}",
    r"\textasciitilde": "~", r"\textasciicircum": "^", r"\textbackslash": "\\",
    r"\ldots": "...", r"\dots": "...", r"\LaTeX": "LaTeX", r"\TeX": "TeX",
    r"\textbar": "|", r"\textbullet": "•", r"\textendash": "–", r"\textemdash": "—",
    r"\textless": "<", r"\textgreater": ">", r"\copyright": "©", r"\textregistered": "®",
    r"\texttrademark": "™", r"\quad": " ", r"\qquad": " ", r"\,": " ", r"\ ": " ", r"\;": " ",
}
_DROP_WITH_ARG = {"vspace", "hspace", "label", "color", "fontsize", "setlength", "addtolength", "phantom", "includegraphics"}
_KEEP_CONTENT = {
    "underline", "small", "large", "Large", "LARGE", "huge", "Huge", "normalsize", "footnotesize", "scriptsize",
    "tiny", "scshape", "textsc", "textrm", "textsf", "texttt", "mbox", "text", "textnormal", "uline", "makebox",
    "centering", "raggedright", "MakeUppercase", "textup", "textcolor", "faIcon", "fa", "hl", "textmd",
}


def latex_to_text(s: str) -> str:
    if not s:
        return ""
    s = strip_comments(s)
    out = _convert(s)
    out = out.replace("---", "—").replace("--", "–").replace("``", "“").replace("''", "”")
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r" *\n *", "\n", out)
    return out.strip()


def _convert(s: str) -> str:
    res: list[str] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "\\":
            # symbol escapes
            two = s[i:i + 2]
            matched_sym = None
            for sym, rep in _SIMPLE_SYMBOLS.items():
                if s.startswith(sym, i) and (not sym[1:].isalpha() or i + len(sym) >= n or not s[i + len(sym)].isalpha()):
                    matched_sym = (sym, rep)
                    break
            if matched_sym:
                res.append(matched_sym[1])
                i += len(matched_sym[0])
                continue
            if two == "\\\\":
                res.append("\n")
                i += 2
                # optional [len]
                k = skip_ws(s, i)
                if k < n and s[k] == "[":
                    e = match_brace(s, k, "[", "]")
                    if e > 0:
                        i = e + 1
                continue
            m = _MACRO_RX.match(s, i)
            if not m:
                # accent like \'e or \"o
                if i + 1 < n and s[i + 1] in "'`^\"~=.":
                    j = i + 2
                    if j < n and s[j] == "{":
                        e = match_brace(s, j)
                        res.append(s[j + 1:e] if e > 0 else "")
                        i = e + 1 if e > 0 else j + 1
                    else:
                        res.append(s[j:j + 1])
                        i = j + 1
                    continue
                i += 1
                continue
            name = m.group(1)
            j = m.end()
            if name in ("textbf", "bfseries"):
                if name == "bfseries":
                    i = j
                    continue
                r = read_args(s, j, 1, allow_optional=False)
                if r:
                    inner = _convert(r[0][0]).strip()
                    res.append(f"**{inner}**" if inner else "")
                    i = r[1]
                    continue
            if name in ("textit", "emph", "textsl", "itshape"):
                if name == "itshape":
                    i = j
                    continue
                r = read_args(s, j, 1, allow_optional=False)
                if r:
                    inner = _convert(r[0][0]).strip()
                    res.append(f"*{inner}*" if inner else "")
                    i = r[1]
                    continue
            if name == "href":
                r = read_args(s, j, 2, allow_optional=False)
                if r:
                    url, text = r[0]
                    t = _convert(text).strip()
                    res.append(f"[{t}]({url.strip()})" if t else url.strip())
                    i = r[1]
                    continue
            if name == "url":
                r = read_args(s, j, 1, allow_optional=False)
                if r:
                    res.append(r[0][0].strip())
                    i = r[1]
                    continue
            if name in _DROP_WITH_ARG:
                r = read_args(s, j, 1)
                if name == "textcolor":
                    pass
                i = r[1] if r else j
                continue
            if name == "textcolor":
                r = read_args(s, j, 2)
                if r:
                    res.append(_convert(r[0][1]))
                    i = r[1]
                    continue
            if name in ("begin", "end"):
                r = read_args(s, j, 1, allow_optional=False)
                i = r[1] if r else j
                if name == "begin":
                    # skip environment options like [leftmargin=...] or {tabular spec}
                    k = skip_ws(s, i)
                    while k < n and s[k] in "[{" and (s[k] == "[" or (r and r[0][0].startswith("tabular"))):
                        e = match_brace(s, k, s[k], "]" if s[k] == "[" else "}")
                        if e < 0:
                            break
                        i = e + 1
                        k = skip_ws(s, i)
                continue
            if name in ("item",):
                res.append("\n")
                i = j
                k = skip_ws(s, i)
                if k < n and s[k] == "[":
                    e = match_brace(s, k, "[", "]")
                    if e > 0:
                        i = e + 1
                continue
            if name in ("hfill", "newline", "linebreak", "par", "noindent", "centering", "vfill", "titlerule", "hline", "bigskip", "medskip", "smallskip", "newpage", "clearpage", "extracolsep"):
                res.append(" " if name not in ("newline", "linebreak", "par") else "\n")
                i = j
                continue
            # generic macro: keep content of first brace argument(s)
            i = j
            continue
        if ch == "%" and not is_escaped(s, i):
            while i < n and s[i] != "\n":
                i += 1
            continue
        if ch in "{}":
            i += 1
            continue
        if ch == "$":
            # inline math: keep simple content (e.g. $|$ -> |)
            e = s.find("$", i + 1)
            if e > 0:
                inner = s[i + 1:e]
                inner = inner.replace("\\sim", "~").replace("\\cdot", "·").replace("\\times", "×").replace("\\rightarrow", "→").replace("\\bullet", "•").replace("\\%", "%")
                inner = re.sub(r"\\[A-Za-z]+", "", inner)
                res.append(inner.replace("{", "").replace("}", "").replace("^", "").strip())
                i = e + 1
                continue
        if ch == "&":
            res.append(" | ")
            i += 1
            continue
        if ch == "~":
            res.append(" ")
            i += 1
            continue
        res.append(ch)
        i += 1
    return "".join(res)


def plain(text: str) -> str:
    """Strip light markdown from converted text."""
    t = re.sub(r"\[([^\]]*)\]\(([^)]*)\)", r"\1", text or "")
    t = t.replace("**", "").replace("*", "")
    return re.sub(r"\s+", " ", t).strip()


# ---------------------------------------------------------------------------
# text -> LaTeX
# ---------------------------------------------------------------------------
_UNICODE_MAP = {
    "–": "--", "—": "---", "‘": "`", "’": "'", "“": "``", "”": "''", "•": "\\textbullet{}",
    "…": "...", "→": "$\\rightarrow$", "←": "$\\leftarrow$", "×": "$\\times$", "≥": "$\\geq$",
    "≤": "$\\leq$", "±": "$\\pm$", "₹": "Rs.", "€": "EUR ", "£": "GBP ", "©": "\\copyright{}",
    "®": "\\textregistered{}", "™": "\\texttrademark{}", "°": "$^{\\circ}$", "·": "$\\cdot$",
    "\u00a0": " ", "\u200b": "", "|": "$|$",
}
_ESCAPES = {
    "\\": "\\textbackslash{}", "&": "\\&", "%": "\\%", "$": "\\$", "#": "\\#", "_": "\\_",
    "{": "\\{", "}": "\\}", "~": "\\textasciitilde{}", "^": "\\textasciicircum{}",
    "<": "\\textless{}", ">": "\\textgreater{}",
}


def escape_latex(text: str) -> str:
    out = []
    for ch in text or "":
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ch in _UNICODE_MAP:
            out.append(_UNICODE_MAP[ch])
        elif ord(ch) < 128:
            out.append(ch)
        else:
            # Latin letters with accents are fine with LaTeX's default utf8 input;
            # anything else (emoji, CJK, symbols) is folded or dropped so the
            # document always compiles.
            if unicodedata.category(ch).startswith("L") and ord(ch) < 0x250:
                out.append(ch)
            else:
                folded = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
                out.append(escape_latex(folded) if folded else "")
    return "".join(out)


def text_to_latex(text: str) -> str:
    """Convert light-markdown text into LaTeX (escaping everything else)."""
    if not text:
        return ""
    tokens: list[str] = []

    def stash(v: str) -> str:
        tokens.append(v)
        return f"\x00{len(tokens) - 1}\x00"

    t = text
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: stash("\\href{" + m.group(2).replace("%", "\\%").replace("#", "\\#") + "}{" + escape_latex(m.group(1)) + "}"), t)
    t = re.sub(r"\*\*(.+?)\*\*", lambda m: stash("\\textbf{" + escape_latex(m.group(1)) + "}"), t)
    t = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", lambda m: stash("\\emph{" + escape_latex(m.group(1)) + "}"), t)
    t = escape_latex(t)
    t = re.sub(r"\x00(\d+)\x00", lambda m: tokens[int(m.group(1))], t)
    return t


def url_display(url: str) -> str:
    u = re.sub(r"^https?://", "", (url or "").strip())
    u = re.sub(r"^www\.", "", u)
    return u.rstrip("/")
