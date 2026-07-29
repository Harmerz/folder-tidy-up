"""Archive inspection - read entry names, no extraction. PRD 10.2, 28."""
from __future__ import annotations

import zipfile
from pathlib import Path

MAX_ENTRIES = 40


def extract(path: Path) -> dict:
    ext = path.suffix.lower()
    if ext == ".zip":
        return _zip(path)
    # rar/7z: no stdlib reader; use filename only (PRD 28 allows this).
    return {"text": "", "title": path.stem, "status": "names_only",
            "entries": [], "note": f"{ext} entry list needs external tool"}


def _zip(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()[:MAX_ENTRIES]
    except Exception as e:
        return {"text": "", "title": path.stem, "status": "error", "note": str(e)}
    is_code = any(n.endswith((".py", ".js", ".ts", ".java", ".go", ".rs", "package.json"))
                  for n in names)
    kind = "source code archive" if is_code else "archive"
    text = f"{kind} containing:\n" + "\n".join(names)
    return {"text": text, "title": path.stem, "status": "ok",
            "entries": names, "kind": kind}
