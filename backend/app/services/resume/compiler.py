"""pdflatex wrapper (sandboxed: no shell-escape, no reading/writing outside the job dir)."""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass

from ...config import settings


@dataclass
class CompileResult:
    ok: bool
    pdf: bytes = b""
    pages: int = 0
    fill: float = 0.0  # fraction of the last page height used by content
    log_excerpt: str = ""
    error: str = ""


def latex_available() -> bool:
    return shutil.which(settings.pdflatex_path) is not None


def _excerpt(log: str) -> str:
    lines = log.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if ln.startswith("!") or "Error" in ln or "not found" in ln:
            out.extend(lines[i:i + 4])
    return "\n".join(out[:30]) or "\n".join(lines[-20:])


def compile_tex(tex: str, timeout: int = 45) -> CompileResult:
    if not latex_available():
        return CompileResult(False, error="pdflatex is not installed on this server (see docs/DEPLOYMENT.md).")
    with tempfile.TemporaryDirectory(prefix="venator-tex-") as d:
        path = os.path.join(d, "resume.tex")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(tex)
        env = dict(os.environ)
        env.update({"openin_any": "p", "openout_any": "p", "shell_escape": "f", "TEXMFOUTPUT": d, "max_print_line": "200"})
        try:
            proc = subprocess.run(
                [settings.pdflatex_path, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "resume.tex"],
                cwd=d, env=env, capture_output=True, timeout=timeout, text=True, errors="replace",
            )
        except subprocess.TimeoutExpired:
            return CompileResult(False, error="LaTeX compilation timed out.")
        log = ""
        logp = os.path.join(d, "resume.log")
        if os.path.exists(logp):
            log = open(logp, encoding="utf-8", errors="replace").read()
        pdfp = os.path.join(d, "resume.pdf")
        if proc.returncode != 0 or not os.path.exists(pdfp):
            missing = re.search(r"File `([^']+)' not found", log)
            err = f"Missing LaTeX package/file: {missing.group(1)}" if missing else "LaTeX compilation failed"
            return CompileResult(False, error=err, log_excerpt=_excerpt(log or proc.stdout))
        pdf = open(pdfp, "rb").read()
    pages, fill = pdf_layout(pdf)
    return CompileResult(True, pdf=pdf, pages=pages, fill=fill)


def pdf_layout(pdf: bytes) -> tuple[int, float]:
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(pdf)) as doc:
            pages = len(doc.pages)
            last = doc.pages[-1]
            words = last.extract_words()
            if not words:
                return pages, 0.0
            bottom = max(w["bottom"] for w in words)
            top_margin = min(w["top"] for w in words)
            usable = last.height - top_margin - 18  # approx bottom margin
            return pages, max(0.0, min(1.0, (bottom - top_margin) / max(usable, 1)))
    except Exception:
        try:
            from pypdf import PdfReader

            return len(PdfReader(io.BytesIO(pdf)).pages), 0.0
        except Exception:
            return 0, 0.0


def pdf_text(pdf: bytes) -> str:
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(pdf)) as doc:
            return "\n".join((p.extract_text() or "") for p in doc.pages)
    except Exception:
        return ""
