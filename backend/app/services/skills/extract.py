"""Deterministic skill extraction / canonicalisation / matching."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from .taxonomy import FAMILIES, IMPLIES, TAXONOMY


@dataclass(frozen=True)
class SkillDef:
    canonical: str
    category: str
    group: str


_LIST_CTX_BEFORE = r"(?:(?<=^)|(?<=[\s,/(|;:•·\-]))"
_LIST_CTX_AFTER = r"(?=$|[\s,/)|;:.•·])"


def _alias_pattern(alias: str) -> tuple[str, bool, bool]:
    cs = alias.startswith("!") or alias.startswith("~")
    ctx = alias.startswith("~")
    alias = alias.lstrip("!~")
    esc = re.escape(alias)
    # word boundaries that also work for C++, C#, .NET, Node.js …
    left = r"(?<![A-Za-z0-9_+#.])" if alias[0].isalnum() else r"(?<![A-Za-z0-9_])"
    right = r"(?![A-Za-z0-9_+#])" if alias[-1].isalnum() else r"(?![A-Za-z0-9_])"
    if alias[-1] in "+#":
        right = r"(?![A-Za-z0-9_+#])"
    pat = left + esc + right
    return pat, cs, ctx


@lru_cache(maxsize=1)
def _index():
    defs: dict[str, SkillDef] = {}
    lookup: dict[str, str] = {}
    patterns: list[tuple[re.Pattern, str, bool]] = []
    for category, block in TAXONOMY.items():
        for entry in block["skills"]:
            parts = entry.split("|")
            canonical = parts[0].lstrip("!~")
            defs[canonical] = SkillDef(canonical, category, block["group"])
            for alias in parts:
                plain = alias.lstrip("!~")
                lookup.setdefault(plain.lower(), canonical)
                pat, cs, ctx = _alias_pattern(alias)
                flags = 0 if cs else re.IGNORECASE
                patterns.append((re.compile(pat, flags), canonical, ctx))
    # longer aliases first so "Spring Boot" wins over "Spring"
    patterns.sort(key=lambda p: -len(p[0].pattern))
    return defs, lookup, patterns


def skill_def(name: str) -> SkillDef:
    defs, lookup, _ = _index()
    can = lookup.get(name.strip().lower())
    if can:
        return defs[can]
    clean = re.sub(r"\s+", " ", name.strip())
    return SkillDef(clean, "Other", "Other Skills")


def canonical(name: str) -> str:
    return skill_def(name).canonical


_LIST_CONTEXT = re.compile(r"[,/|;•·]|\band\b|\bor\b|:\s*$")


def _in_list_context(text: str, start: int, end: int) -> bool:
    before = text[max(0, start - 3):start]
    after = text[end:end + 3]
    return bool(re.search(r"[,/|;:(•·]\s*$", before) or re.match(r"\s*[,/|;)•·]", after) or re.search(r"\band\s*$", before))


def extract_skills(text: str) -> list[str]:
    """Return canonical skills in order of first appearance."""
    if not text:
        return []
    _, _, patterns = _index()
    found: dict[str, int] = {}
    taken: list[tuple[int, int]] = []
    for rx, can, ctx in patterns:
        for m in rx.finditer(text):
            s, e = m.span()
            if any(s < te and e > ts for ts, te in taken):
                continue  # overlapping a longer alias already matched (e.g. "Spring" inside "Spring Boot")
            if ctx and not _in_list_context(text, s, e):
                continue
            taken.append((s, e))
            if can not in found or s < found[can]:
                found[can] = s
    return [k for k, _ in sorted(found.items(), key=lambda kv: kv[1])]


def expand_implied(skills: set[str] | list[str]) -> set[str]:
    out = set(skills)
    frontier = list(out)
    while frontier:
        s = frontier.pop()
        for imp in IMPLIES.get(s, []):
            if imp not in out:
                out.add(imp)
                frontier.append(imp)
    return out


@lru_cache(maxsize=1)
def _family_of() -> dict[str, list[set[str]]]:
    m: dict[str, list[set[str]]] = {}
    for fam in FAMILIES:
        for s in fam:
            m.setdefault(s, []).append(fam)
    return m


def match_skills(user_skills: set[str], wanted: list[str]) -> tuple[list[str], list[tuple[str, str]], list[str]]:
    """Return (matched, partial[(wanted, have)], missing)."""
    have = expand_implied({canonical(s) for s in user_skills})
    have_lower = {h.lower() for h in have}
    fam = _family_of()
    matched, partial, missing = [], [], []
    for w in wanted:
        cw = canonical(w)
        if cw in have or cw.lower() in have_lower:
            matched.append(cw)
            continue
        alt = None
        for f in fam.get(cw, []):
            inter = f & have
            if inter:
                alt = sorted(inter)[0]
                break
        if alt:
            partial.append((cw, alt))
        else:
            missing.append(cw)
    return matched, partial, missing


def split_skill_list(text: str) -> list[str]:
    """Split "Java, Spring Boot (REST), SQL / MySQL and Git" -> items."""
    text = re.sub(r"\s+", " ", text or "").strip().strip(".")
    if not text:
        return []
    depth, cur, out = 0, "", []
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if depth == 0 and ch in ",;|•·":
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    items = []
    for it in out:
        it = it.strip(" -–—:.")
        if not it:
            continue
        if re.search(r"\band\b", it) and len(it.split()) <= 6 and not re.search(r"(Data Structures and Algorithms|Learning and Development|Training and Development|Compensation and Benefits|Diversity and Inclusion|Identity and Access)", it, re.I):
            items.extend(p.strip() for p in re.split(r"\band\b", it) if p.strip())
        else:
            items.append(it)
    return items
