"""TXT / Markdown extraction. PRD 10.3. Stdlib only."""
from __future__ import annotations

from pathlib import Path

MAX_CHARS = 8000


def _decode(raw: bytes) -> str:
    try:
        from charset_normalizer import from_bytes  # optional
        best = from_bytes(raw).best()
        if best:
            return str(best)
    except Exception:
        pass
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def extract(path: Path) -> dict:
    raw = path.read_bytes()[: MAX_CHARS * 4]
    text = _decode(raw)[:MAX_CHARS]
    title = ""
    for line in text.splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            title = s[:120]
            break
    return {"text": text, "title": title, "status": "ok"}
