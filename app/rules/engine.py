"""User rules engine. PRD 10.23, 15.

Decision priority (PRD 10.23):
    user rule > safety rule > existing project rule > AI recommendation > default taxonomy

A rule matches on one condition and either forces a destination or pins the file in place.
Conditions:
    filename_contains   substring of the filename (case-insensitive)
    content_contains    substring of extracted/OCR text (case-insensitive)
    extension_is        ".zip" style extension match
    folder_is           file currently lives in this folder name
    never_move          file in this folder is never moved (destination ignored)
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from ..database import repository as repo

CONDITION_TYPES = ("filename_contains", "content_contains", "extension_is",
                   "folder_is", "never_move")


@dataclass
class RuleMatch:
    rule_name: str
    destination: Optional[str]     # None => keep in place
    pin: bool = False              # never_move


def _folder_names(path: Path) -> set[str]:
    return {p.lower() for p in path.parts}


def match(rules: list[dict], *, filename: str, extension: str,
          folder_path: Path, text: str) -> Optional[RuleMatch]:
    """Return the first matching rule (rules already sorted by priority)."""
    fname = filename.lower()
    ext = extension.lower()
    body = (text or "").lower()
    folders = _folder_names(folder_path)

    for r in rules:
        ctype = r["condition_type"]
        val = (r["condition_value"] or "").lower().strip()
        if not val and ctype != "never_move":
            continue
        hit = False
        if ctype == "filename_contains":
            hit = val in fname
        elif ctype == "content_contains":
            hit = val in body or val in fname
        elif ctype == "extension_is":
            hit = ext == (val if val.startswith(".") else f".{val}")
        elif ctype == "folder_is":
            hit = val in folders
        elif ctype == "never_move":
            hit = val in folders
        if hit:
            if ctype == "never_move":
                return RuleMatch(r["rule_name"] or "never_move", None, pin=True)
            return RuleMatch(r["rule_name"] or "rule", r["destination"] or None)
    return None


def load_rules() -> list[dict]:
    return repo.list_rules(enabled_only=True)
