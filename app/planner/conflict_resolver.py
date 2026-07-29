"""Resolve destination name conflicts without overwriting. PRD 10.19."""
from __future__ import annotations

from pathlib import Path


def resolve(dest_dir: Path, filename: str, reserved: set[str]) -> str:
    """Return a filename that does not collide with existing files or `reserved`
    (paths already claimed earlier in the same plan). Never overwrites."""
    stem = Path(filename).stem
    ext = Path(filename).suffix
    candidate = filename
    n = 2
    while True:
        full = dest_dir / candidate
        key = str(full).lower()
        if not full.exists() and key not in reserved:
            reserved.add(key)
            return candidate
        candidate = f"{stem} {n}{ext}"
        n += 1
