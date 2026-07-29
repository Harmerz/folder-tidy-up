"""Version-family detection. PRD 10.15.

Groups files that look like versions of one document:
    proposal.docx / proposal-final.docx / proposal-final-v2.docx / proposal new.docx
Never deletes anything - it only suggests clearer names, ordered oldest -> newest.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import naming

_SPLIT = re.compile(r"[\s_\-.]+")
# version-ish tokens and the rank they imply
_MARKERS = [
    (re.compile(r"^v?(\d+)$"), None),                  # v2 / 2 -> numeric rank
    (re.compile(r"^(draft)$", re.I), 0),
    (re.compile(r"^(new|latest|final|fix\d*|edited|revised)$", re.I), 1),
]
_STRIP = re.compile(r"\b(final|new|latest|copy|draft|edited|revised|fix\d*|v?\d+)\b", re.I)


@dataclass
class VersionGroup:
    base: str
    paths: list[Path] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)   # path -> suggested name


def base_key(name: str) -> str:
    stem = Path(name).stem
    stem = _STRIP.sub(" ", stem)
    return " ".join(t for t in _SPLIT.split(stem) if t).lower()


def _rank(path: Path) -> tuple[int, float]:
    """(version score, mtime) - higher score = later version."""
    stem = Path(path.name).stem
    score = 0
    for tok in _SPLIT.split(stem):
        for pattern, fixed in _MARKERS:
            m = pattern.match(tok)
            if not m:
                continue
            if fixed is None:
                try:
                    score = max(score, int(m.group(1)) + 1)
                except ValueError:
                    pass
            else:
                score = max(score, fixed + 1)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = 0.0
    return score, mtime


def find_groups(paths: list[Path], min_size: int = 2) -> list[VersionGroup]:
    buckets: dict[str, list[Path]] = {}
    for p in paths:
        key = base_key(p.name)
        if key:
            buckets.setdefault(f"{key}|{p.suffix.lower()}", []).append(p)

    groups: list[VersionGroup] = []
    for key, bucket in buckets.items():
        if len(bucket) < min_size:
            continue
        ordered = sorted(bucket, key=_rank)
        base = key.split("|")[0]
        pretty = naming.apply_style(base, "title")
        labels: dict[str, str] = {}
        for i, p in enumerate(ordered):
            if i == 0:
                suffix = "Draft"
            elif i == len(ordered) - 1:
                suffix = "Final"
            else:
                suffix = f"Revision {i}"
            labels[str(p)] = naming.sanitize_stem(f"{pretty} {suffix}") + p.suffix.lower()
        groups.append(VersionGroup(base=pretty, paths=ordered, labels=labels))
    return groups
