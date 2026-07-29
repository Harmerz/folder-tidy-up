"""Filename sanitizing + style. PRD 10.7, 15, 23."""
from __future__ import annotations

import re

from ..config import defaults


def sanitize_stem(stem: str) -> str:
    """Strip illegal chars, reserved names, collapse whitespace, cap length."""
    for ch in defaults.ILLEGAL_NAME_CHARS:
        stem = stem.replace(ch, " ")
    stem = re.sub(r"\s+", " ", stem).strip(" .")     # no trailing dot/space (Windows)
    if not stem:
        stem = "Untitled"
    if stem.upper() in defaults.RESERVED_WINDOWS_NAMES:
        stem = f"{stem} file"
    if len(stem) > defaults.MAX_NAME_LENGTH:
        stem = stem[: defaults.MAX_NAME_LENGTH].rstrip()
    return stem


def drop_noise(stem: str) -> str:
    words = re.split(r"[\s_\-]+", stem)
    kept = []
    for w in words:
        lw = w.lower()
        if lw in defaults.NOISE_WORDS and lw not in defaults.IMPORTANT_WORDS:
            continue
        kept.append(w)
    return " ".join(kept) if kept else stem


def apply_style(stem: str, style: str) -> str:
    if style == "sentence":
        return stem[:1].upper() + stem[1:].lower() if stem else stem
    if style == "title":
        return " ".join(
            w if (w.isupper() and len(w) <= 4) else w.capitalize()
            for w in stem.split()
        )
    return stem  # date_first / context_first handled by caller composing tokens


def build_filename(title: str, extension: str, style: str = "title",
                   date_prefix: str = "", context_prefix: str = "") -> str:
    stem = drop_noise(title)
    if style == "date_first" and date_prefix:
        stem = f"{date_prefix} {stem}"
    elif style == "context_first" and context_prefix:
        stem = f"{context_prefix} {stem}"
    else:
        stem = apply_style(stem, style)
    stem = sanitize_stem(stem)
    ext = extension if extension.startswith(".") else f".{extension}" if extension else ""
    return f"{stem}{ext.lower()}"
