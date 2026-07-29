"""Recent folders list. PRD 12.1.

Stored next to the history DB, not in `.env` - it is UI state, not configuration.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from ..config.settings import app_data_dir

MAX_RECENT = 8


def _path() -> Path:
    return app_data_dir() / "recent_folders.json"


def load() -> list[str]:
    p = _path()
    if not p.exists():
        return []
    try:
        items = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return [i for i in items if isinstance(i, str) and Path(i).is_dir()][:MAX_RECENT]


def add(folder: str | Path) -> list[str]:
    folder = str(Path(folder).resolve())
    items = [i for i in load() if i.lower() != folder.lower()]
    items.insert(0, folder)
    items = items[:MAX_RECENT]
    try:
        _path().write_text(json.dumps(items, indent=2), encoding="utf-8")
    except OSError:
        pass
    return items


def downloads_folder() -> Path | None:
    """The user's Downloads folder, the usual first target (PRD 12.1)."""
    candidates = []
    up = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    if up:
        candidates.append(Path(up) / "Downloads")
    candidates.append(Path.home() / "Downloads")
    for c in candidates:
        if c.is_dir():
            return c
    return None
