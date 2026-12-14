"""Extraction de texte multi-format.

- .txt / .md / .csv : lecture directe
- .eml              : en-têtes utiles + corps texte
- .docx             : paragraphes et tableaux
- .pdf              : couche texte native ; OCR page par page si la page est scannée
- .png / .jpg / ... : OCR Tesseract (français)
"""

from __future__ import annotations

import email
import io
import os
import shutil
from dataclasses import dataclass
from email import policy
from pathlib import Path

import pdfplumber
import pytesseract
from PIL import Image, ImageOps

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
TEXT_EXT = {".txt", ".md", ".csv", ".log"}
OCR_LANG = "fra"
MIN_NATIVE_CHARS = 25  # en dessous, une page PDF est considérée comme scannée

# Sous Windows, Tesseract n'est souvent pas dans le PATH : on le cherche
# dans la variable TESSERACT_CMD, puis dans le dossier d'installation par défaut.
_tess = os.environ.get("TESSERACT_CMD")
if not _tess and not shutil.which("tesseract"):
    for cand in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                 r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"):
        if os.path.exists(cand):
            _tess = cand
            break
if _tess:
    pytesseract.pytesseract.tesseract_cmd = _tess


@dataclass
class Extraction:
    text: str
    method: str  # "texte", "ocr" ou "mixte"


def _ocr_image(img: Image.Image) -> str:
    img = ImageOps.grayscale(img)
    # Les scans à faible résolution sont agrandis : Tesseract lit mieux vers 300 dpi
    if img.width < 1600:
        factor = 1600 / img.width
        img = img.resize((int(img.width * factor), int(img.height * factor)))
    return pytesseract.image_to_string(img, lang=OCR_LANG, config="--psm 6")


def _extract_pdf(path: Path) -> Extraction:
    import pymupdf as fitz  # uniquement pour rendre les pages scannées

    parts, methods = [], set()
    with pdfplumber.open(path) as pdf:
        doc = None
        for i, page in enumerate(pdf.pages):
            native = page.extract_text() or ""
            if len(native.strip()) >= MIN_NATIVE_CHARS:
                parts.append(native)
                methods.add("texte")
                continue
            if doc is None:
                doc = fitz.open(path)
            pix = doc[i].get_pixmap(dpi=300)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            parts.append(_ocr_image(img))
            methods.add("ocr")
    method = "mixte" if len(methods) > 1 else (methods.pop() if methods else "texte")
    return Extraction("\n".join(parts), method)


def _extract_eml(path: Path) -> Extraction:
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    headers = [f"{h}: {msg[h]}" for h in ("From", "To", "Cc", "Subject") if msg[h]]
    body = msg.get_body(preferencelist=("plain", "html"))
    content = body.get_content() if body else ""
    return Extraction("\n".join(headers) + "\n\n" + content, "texte")


def _extract_docx(path: Path) -> Extraction:
    import docx

    d = docx.Document(str(path))
    lines = [p.text for p in d.paragraphs]
    for table in d.tables:
        for row in table.rows:
            lines.append(" | ".join(c.text for c in row.cells))
    return Extraction("\n".join(lines), "texte")


def extract_text(path: str | Path) -> Extraction:
    path = Path(path)
    ext = path.suffix.lower()
    if ext in TEXT_EXT:
        return Extraction(path.read_text(encoding="utf-8", errors="replace"), "texte")
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext == ".eml":
        return _extract_eml(path)
    if ext == ".docx":
        return _extract_docx(path)
    if ext in IMAGE_EXT:
        return Extraction(_ocr_image(Image.open(path)), "ocr")
    raise ValueError(f"Format non pris en charge : {ext}")
