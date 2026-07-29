"""Duplicate detection. PRD 10.14.

Exact  : SHA-256 over file bytes (size pre-filter to avoid hashing everything).
Near   : normalized filename similarity + perceptual hash for images (if imagehash
         is installed). Detection only - the app never deletes anything (PRD 5.2).
"""
from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..config import defaults

_CHUNK = 1 << 20
_NOISE = re.compile(r"[\s_\-()]+")
_TRAIL = re.compile(r"\b(copy|final|new|latest|v?\d+)\b", re.I)


@dataclass
class DupGroup:
    kind: str                      # "exact" | "near"
    paths: list[Path] = field(default_factory=list)
    detail: str = ""

    @property
    def keep_newest(self) -> Path:
        return max(self.paths, key=lambda p: p.stat().st_mtime)

    @property
    def keep_oldest(self) -> Path:
        return min(self.paths, key=lambda p: p.stat().st_mtime)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()


def normalized_stem(name: str) -> str:
    stem = Path(name).stem.lower()
    stem = _TRAIL.sub(" ", stem)
    return _NOISE.sub(" ", stem).strip()


def _phash(path: Path):
    try:
        import imagehash
        from PIL import Image
        with Image.open(path) as im:
            return imagehash.phash(im)
    except Exception:
        return None


def find_exact(paths: list[Path]) -> list[DupGroup]:
    by_size: dict[int, list[Path]] = {}
    for p in paths:
        try:
            by_size.setdefault(p.stat().st_size, []).append(p)
        except OSError:
            continue
    groups: list[DupGroup] = []
    for size, bucket in by_size.items():
        if len(bucket) < 2 or size == 0:
            continue
        by_hash: dict[str, list[Path]] = {}
        for p in bucket:
            try:
                by_hash.setdefault(sha256(p), []).append(p)
            except OSError:
                continue
        for digest, same in by_hash.items():
            if len(same) > 1:
                groups.append(DupGroup("exact", same, f"sha256 {digest[:12]} | {size} bytes"))
    return groups


def find_near(paths: list[Path], threshold: float = 0.88) -> list[DupGroup]:
    """Filename-similarity groups, plus perceptual-hash groups for images."""
    groups: list[DupGroup] = []
    used: set[Path] = set()

    # images: perceptual hash
    images = [p for p in paths if p.suffix.lower() in defaults.IMAGE_EXTS]
    hashes = [(p, _phash(p)) for p in images]
    hashes = [(p, h) for p, h in hashes if h is not None]
    for i, (p, h) in enumerate(hashes):
        if p in used:
            continue
        near = [p]
        for q, hq in hashes[i + 1:]:
            if q in used:
                continue
            if (h - hq) <= 5:                     # hamming distance
                near.append(q)
                used.add(q)
        if len(near) > 1:
            used.add(p)
            groups.append(DupGroup("near", near, "similar image (perceptual hash)"))

    # everything else: normalized filename similarity
    rest = [p for p in paths if p not in used]
    stems = [(p, normalized_stem(p.name)) for p in rest]
    for i, (p, s) in enumerate(stems):
        if p in used or not s:
            continue
        near = [p]
        for q, sq in stems[i + 1:]:
            if q in used or p.suffix.lower() != q.suffix.lower():
                continue
            if difflib.SequenceMatcher(None, s, sq).ratio() >= threshold:
                near.append(q)
                used.add(q)
        if len(near) > 1:
            used.add(p)
            groups.append(DupGroup("near", near, f"similar name '{s}'"))
    return groups


def find_all(paths: list[Path]) -> list[DupGroup]:
    exact = find_exact(paths)
    claimed = {p for g in exact for p in g.paths}
    near = [g for g in find_near([p for p in paths if p not in claimed])]
    return exact + near
