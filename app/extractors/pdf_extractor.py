"""PDF extraction via PyMuPDF (optional). PRD 10.3.

Degrades gracefully: if pymupdf missing, returns status 'no_extractor'.
"""
from __future__ import annotations

from pathlib import Path

MAX_PAGES = 5
MAX_CHARS = 8000


def available() -> bool:
    try:
        import fitz  # noqa: F401  (pymupdf)
        return True
    except ImportError:
        return False


def extract(path: Path) -> dict:
    try:
        import fitz
    except ImportError:
        return {"text": "", "title": "", "status": "no_extractor",
                "note": "pip install pymupdf for PDF reading"}
    try:
        doc = fitz.open(path)
    except Exception as e:
        return {"text": "", "title": "", "status": "error", "note": str(e)}

    if doc.needs_pass:                       # encrypted (PRD 21)
        return {"text": "", "title": "", "status": "encrypted",
                "note": "password protected"}

    meta_title = (doc.metadata or {}).get("title", "") or ""
    parts, total = [], 0
    for i, page in enumerate(doc):
        if i >= MAX_PAGES or total >= MAX_CHARS:
            break
        t = page.get_text().strip()
        if t:
            parts.append(t)
            total += len(t)
    doc.close()
    text = "\n".join(parts)[:MAX_CHARS]
    if not text.strip():
        return {"text": "", "title": meta_title, "status": "no_text_layer",
                "note": "scanned PDF - needs OCR"}
    return {"text": text, "title": meta_title.strip(), "status": "ok"}
