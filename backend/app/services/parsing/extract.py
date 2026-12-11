"""Text extraction from PDF / DOCX / TXT / images with light layout info."""
from __future__ import annotations

import io
import re
import shutil
from dataclasses import dataclass, field

BULLET_CHARS = "•●▪■◦○▸►➢➤✓✔-–—*·"
BULLET_RX = re.compile(r"^\s*([•●▪■◦○▸►➢➤✓✔·*]|[-–—](?=\s)|\d{1,2}[.)](?=\s))\s*")


@dataclass
class Line:
    text: str
    left: str = ""
    right: str = ""
    bold: bool = False
    italic: bool = False
    size: float = 0.0
    x0: float = 0.0
    bullet: bool = False
    page: int = 0

    def __post_init__(self):
        if not self.left:
            self.left = self.text


@dataclass
class Extracted:
    text: str
    lines: list[Line] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    kind: str = "text"
    pages: int = 0


def _clean(s: str) -> str:
    s = s.replace(" ", " ").replace("", "•").replace("•", "•").replace("ﬁ", "fi").replace("ﬂ", "fl").replace("ﬀ", "ff")
    return re.sub(r"[ \t]+", " ", s).strip()


def extract_pdf(data: bytes) -> Extracted:
    import pdfplumber

    lines: list[Line] = []
    links: list[str] = []
    texts = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for pno, page in enumerate(pdf.pages):
            for h in page.hyperlinks or []:
                uri = h.get("uri")
                if uri and uri not in links:
                    links.append(uri)
            words = page.extract_words(extra_attrs=["fontname", "size"], keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5)
            texts.append(page.extract_text() or "")
            # group words into lines by their 'top'
            rows: list[list[dict]] = []
            for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
                if rows and abs(rows[-1][0]["top"] - w["top"]) <= 2.5:
                    rows[-1].append(w)
                else:
                    rows.append([w])
            for row in rows:
                row.sort(key=lambda w: w["x0"])
                parts: list[list[dict]] = [[row[0]]]
                for w in row[1:]:
                    gap = w["x0"] - parts[-1][-1]["x1"]
                    if gap > max(25.0, 3.2 * float(w.get("size") or 10)):
                        parts.append([w])
                    else:
                        parts[-1].append(w)
                seg_text = [_clean(" ".join(x["text"] for x in p)) for p in parts]
                text = "  |  ".join(seg_text) if len(seg_text) > 1 else seg_text[0]
                fonts = [w.get("fontname", "") for w in parts[0]]
                bold = sum(1 for f in fonts if re.search(r"bold|bx|black|heavy|semibold|cmb", f, re.I)) >= max(1, len(fonts) // 2)
                italic = sum(1 for f in fonts if re.search(r"italic|oblique|cmti|ti\d", f, re.I)) >= max(1, len(fonts) // 2)
                size = max(float(w.get("size") or 0) for w in row)
                ln = Line(
                    text=text,
                    left=seg_text[0],
                    right=" ".join(seg_text[1:]) if len(seg_text) > 1 else "",
                    bold=bold,
                    italic=italic,
                    size=size,
                    x0=row[0]["x0"],
                    page=pno,
                )
                ln.bullet = bool(BULLET_RX.match(ln.left)) and not re.match(r"^\s*-\s*\d", ln.left)
                lines.append(ln)
        pages = len(pdf.pages)
    try:
        from pypdf import PdfReader

        r = PdfReader(io.BytesIO(data))
        for p in r.pages:
            for a in p.get("/Annots") or []:
                obj = a.get_object()
                uri = (obj.get("/A") or {}).get("/URI")
                if uri and str(uri) not in links:
                    links.append(str(uri))
    except Exception:
        pass
    text = "\n".join(texts)
    if len(text.strip()) < 40:
        ocr = _ocr_pdf(data)
        if ocr:
            return Extracted(text=ocr, lines=[Line(text=_clean(t)) for t in ocr.splitlines() if t.strip()], links=links, kind="pdf-ocr", pages=pages)
    return Extracted(text=text, lines=lines, links=links, kind="pdf", pages=pages)


def extract_docx(data: bytes) -> Extracted:
    import docx  # python-docx

    d = docx.Document(io.BytesIO(data))
    lines: list[Line] = []
    links: list[str] = []
    for rel in d.part.rels.values():
        if "hyperlink" in rel.reltype and rel._target:
            links.append(str(rel._target))

    def add_par(p):
        raw = p.text or ""
        if not raw.strip():
            return
        runs = [r for r in p.runs if r.text.strip()]
        bold = bool(runs) and sum(1 for r in runs if r.bold) >= max(1, len(runs) // 2)
        italic = bool(runs) and sum(1 for r in runs if r.italic) >= max(1, len(runs) // 2)
        size = max([r.font.size.pt for r in runs if r.font.size] or [0])
        style = (p.style.name or "").lower() if p.style is not None else ""
        is_list = p._p.pPr is not None and p._p.pPr.numPr is not None or "list" in style
        if "heading" in style or "title" in style:
            bold = True
            size = max(size, 14)
        left, right = raw, ""
        if "\t" in raw:
            segs = [s for s in raw.split("\t") if s.strip()]
            if len(segs) >= 2:
                left, right = segs[0], " ".join(segs[1:])
        text = _clean(left) + ("  |  " + _clean(right) if right else "")
        ln = Line(text=text, left=_clean(left), right=_clean(right), bold=bold, italic=italic, size=size)
        ln.bullet = is_list or bool(BULLET_RX.match(ln.left))
        lines.append(ln)

    for block in d.element.body.iterchildren():
        tag = block.tag.split("}")[-1]
        if tag == "p":
            add_par(docx.text.paragraph.Paragraph(block, d))
        elif tag == "tbl":
            tbl = docx.table.Table(block, d)
            for row in tbl.rows:
                cells = []
                for c in row.cells:
                    t = _clean(c.text)
                    if t and t not in cells:
                        cells.append(t)
                if cells:
                    lines.append(Line(text="  |  ".join(cells), left=cells[0], right=" ".join(cells[1:])))
    text = "\n".join(l.text for l in lines)
    return Extracted(text=text, lines=lines, links=links, kind="docx")


def extract_txt(data: bytes) -> Extracted:
    text = data.decode("utf-8", errors="replace")
    lines = []
    for raw in text.splitlines():
        if raw.strip():
            ln = Line(text=_clean(raw))
            ln.bullet = bool(BULLET_RX.match(ln.text))
            lines.append(ln)
    return Extracted(text=text, lines=lines, kind="text")


def _ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _ocr_pdf(data: bytes) -> str:
    if not _ocr_available():
        return ""
    try:
        import pdfplumber
        import pytesseract  # type: ignore

        out = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages[:6]:
                img = page.to_image(resolution=200).original
                out.append(pytesseract.image_to_string(img))
        return "\n".join(out)
    except Exception:
        return ""


def extract_image(data: bytes) -> Extracted:
    if not _ocr_available():
        return Extracted(text="", kind="image")
    try:
        import pytesseract  # type: ignore
        from PIL import Image

        text = pytesseract.image_to_string(Image.open(io.BytesIO(data)))
    except Exception:
        text = ""
    return Extracted(text=text, lines=[Line(text=_clean(t)) for t in text.splitlines() if t.strip()], kind="image")


def extract_any(filename: str, mime: str, data: bytes) -> Extracted:
    name = (filename or "").lower()
    if name.endswith(".pdf") or mime == "application/pdf":
        return extract_pdf(data)
    if name.endswith(".docx") or "wordprocessingml" in (mime or ""):
        return extract_docx(data)
    if name.endswith((".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff")) or (mime or "").startswith("image/"):
        return extract_image(data)
    return extract_txt(data)
