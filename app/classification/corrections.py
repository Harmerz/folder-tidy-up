"""Learning from user corrections. PRD 10.25.

When the user edits a suggested name or destination before applying, the change is
recorded. Later runs reuse the pattern: same document type / same entity -> the
destination the user actually chose. No model fine-tuning (PRD 10.25 last line).
"""
from __future__ import annotations

import re
from collections import Counter

from ..database import repository as repo

_WORDS = re.compile(r"[a-z0-9]+")


def _tokens(name: str) -> set[str]:
    return set(_WORDS.findall(name.lower()))


def capture(items) -> int:
    """Record every plan item whose name/destination the user edited. Returns count."""
    n = 0
    for it in items:
        orig_name = getattr(it, "original_suggested_name", "") or ""
        orig_dest = getattr(it, "original_destination", "") or ""
        if not orig_name and not orig_dest:
            continue
        if it.suggested_name == orig_name and it.destination_folder == orig_dest:
            continue
        repo.record_correction(it.source_path, it.current_name, orig_name,
                               it.suggested_name, orig_dest, it.destination_folder)
        n += 1
    return n


def learned_destinations() -> list[tuple[set[str], str]]:
    """[(token set from the original filename, destination the user chose)]."""
    out: list[tuple[set[str], str]] = []
    for row in repo.list_corrections():
        dest = (row["user_dest"] or "").strip()
        if not dest or dest == (row["suggested_dest"] or ""):
            continue
        toks = _tokens(row["original_name"] or "") | _tokens(row["user_name"] or "")
        if toks:
            out.append((toks, dest))
    return out


def suggest_destination(filename: str, text: str,
                        learned: list[tuple[set[str], str]],
                        min_overlap: int = 2) -> str | None:
    """Best learned destination for this file, or None. Beats the raw AI suggestion
    but stays below explicit user rules (PRD 10.23 priority chain)."""
    if not learned:
        return None
    hay = _tokens(filename) | _tokens((text or "")[:400])
    votes: Counter[str] = Counter()
    for toks, dest in learned:
        overlap = len(toks & hay)
        if overlap >= min_overlap:
            votes[dest] += overlap
    if not votes:
        return None
    return votes.most_common(1)[0][0]
