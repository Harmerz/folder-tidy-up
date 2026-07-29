"""File type detection beyond extension. PRD 10.2.

Checks extension + magic signature. Flags extension/content mismatch, empty,
and unreadable files. No external deps - signatures inline.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# magic byte signatures -> canonical kind
_SIGNATURES = [
    (b"%PDF-", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"RIFF", "webp_or_riff"),          # WEBP has 'WEBP' at offset 8
    (b"PK\x03\x04", "zip"),             # also docx/xlsx (zip containers)
    (b"Rar!\x1a\x07", "rar"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
]

_EXT_KIND = {
    ".pdf": "pdf", ".png": "png", ".jpg": "jpg", ".jpeg": "jpg",
    ".webp": "webp", ".zip": "zip", ".rar": "rar", ".7z": "7z",
    ".docx": "zip", ".txt": "text", ".md": "text", ".csv": "text", ".json": "text",
}


@dataclass
class Detection:
    kind: str            # detected content kind
    ext_kind: str        # kind implied by extension
    mismatch: bool
    empty: bool
    readable: bool
    note: str = ""


def _sniff(path: Path) -> str:
    try:
        with open(path, "rb") as f:
            head = f.read(16)
    except OSError:
        return "unreadable"
    if not head:
        return "empty"
    for sig, kind in _SIGNATURES:
        if head.startswith(sig):
            if kind == "webp_or_riff":
                return "webp" if head[8:12] == b"WEBP" else "riff"
            return kind
    # printable-ish -> text
    try:
        head.decode("utf-8")
        return "text"
    except UnicodeDecodeError:
        return "binary"


def detect(path: Path) -> Detection:
    ext = path.suffix.lower()
    ext_kind = _EXT_KIND.get(ext, "unknown")
    try:
        size = path.stat().st_size
    except OSError:
        return Detection("unreadable", ext_kind, False, False, False, "stat failed")
    if size == 0:
        return Detection("empty", ext_kind, False, True, True, "empty file")

    sniffed = _sniff(path)
    if sniffed == "unreadable":
        return Detection("unreadable", ext_kind, False, False, False, "cannot open")

    # docx/zip both look like zip; text formats sniff as text. Treat those as OK.
    ok_pairs = {("zip", "zip"), ("text", "text")}
    mismatch = False
    note = ""
    if ext_kind != "unknown" and sniffed not in ("text", "binary"):
        if sniffed != ext_kind and (ext_kind, sniffed) not in ok_pairs:
            # allow jpg/jpeg, webp under riff
            if not (ext_kind == "webp" and sniffed in ("riff", "webp")):
                mismatch = True
                note = f"extension .{ext.lstrip('.')} but content looks like {sniffed}"
    return Detection(sniffed, ext_kind, mismatch, False, True, note)
