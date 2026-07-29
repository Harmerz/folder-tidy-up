"""Route a file to the right extractor. Returns a normalized dict."""
from __future__ import annotations

from pathlib import Path

from . import archive_inspector, docx_extractor, image_metadata, pdf_extractor, text_extractor
from ..config import defaults


def extract(path: Path, use_ocr: bool = False) -> dict:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return pdf_extractor.extract(path)
    if ext == ".docx":
        return docx_extractor.extract(path)
    if ext in {".txt", ".md", ".csv", ".json"}:
        return text_extractor.extract(path)
    if ext in defaults.IMAGE_EXTS:
        return image_metadata.extract(path, use_ocr=use_ocr)
    if ext in defaults.ARCHIVE_EXTS:
        return archive_inspector.extract(path)
    return {"text": "", "title": path.stem, "status": "unsupported"}
