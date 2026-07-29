"""DOCX extraction via python-docx (optional). PRD 10.3.

Fallback: DOCX is a zip; read word/document.xml and strip tags with stdlib.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

MAX_CHARS = 8000
_TAG = re.compile(r"<[^>]+>")
_PARA = re.compile(r"</w:p>")


def extract(path: Path) -> dict:
    try:
        import docx  # python-docx
        d = docx.Document(str(path))
        paras = [p.text for p in d.paragraphs if p.text.strip()]
        for table in d.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        paras.append(cell.text.strip())
        title = ""
        try:
            title = (d.core_properties.title or "").strip()
        except Exception:
            pass
        text = "\n".join(paras)[:MAX_CHARS]
        if not title and paras:
            title = paras[0][:120]
        return {"text": text, "title": title, "status": "ok"}
    except ImportError:
        return _fallback(path)
    except Exception as e:
        return {"text": "", "title": "", "status": "error", "note": str(e)}


def _fallback(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
    except Exception as e:
        return {"text": "", "title": "", "status": "error", "note": str(e)}
    xml = _PARA.sub("\n", xml)
    text = _TAG.sub("", xml)
    text = re.sub(r"\n{2,}", "\n", text).strip()[:MAX_CHARS]
    title = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:120]
    return {"text": text, "title": title, "status": "ok"}
