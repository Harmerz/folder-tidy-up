"""Undo a session. Reverse completed ops in reverse order. PRD 10.21, 21."""
from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from ..database import repository as repo


@dataclass
class UndoResult:
    session_id: str
    restored: int = 0
    dirs_removed: int = 0
    dirs_recreated: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def undo_session(sid: str) -> UndoResult:
    res = UndoResult(session_id=sid)
    ops = repo.session_operations(sid, only_completed=True)  # already seq DESC
    for op in ops:
        otype = op["operation_type"]
        src = op["source_path"]      # original location
        dest = op["destination_path"]
        try:
            if otype == "mkdir":
                p = Path(dest)
                # remove only if we created it and it's now empty
                if p.exists() and p.is_dir() and not any(p.iterdir()):
                    p.rmdir()
                    res.dirs_removed += 1
                repo.mark_reverted(op["id"])
                continue
            if otype == "rmdir":
                # we removed this (empty) folder - put it back
                p = Path(src)
                if not p.exists():
                    p.mkdir(parents=True, exist_ok=True)
                    res.dirs_recreated += 1
                repo.mark_reverted(op["id"])
                continue
            d = Path(dest)
            s = Path(src)
            if not d.exists():
                res.skipped += 1
                res.errors.append(f"missing, cannot restore: {dest}")
                continue
            if s.exists():
                # a new file took the original spot - do not overwrite (PRD 10.21)
                res.skipped += 1
                res.errors.append(f"original path occupied, skipped: {src}")
                continue
            s.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(d), str(s))
            res.restored += 1
            repo.mark_reverted(op["id"])
        except Exception as e:  # noqa: BLE001
            res.errors.append(f"{dest}: {e}")
    repo.finish_session(sid, "reverted", 0, len(res.errors))
    return res
