"""Plan validation before execution. PRD 10.18, 18."""
from __future__ import annotations

import os
from pathlib import Path

from ..config import defaults
from .file_plan import Plan, PlanItem


def _within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def validate_item(item: PlanItem, output_root: Path) -> list[str]:
    errs: list[str] = []
    src = Path(item.source_path)

    # Folder-merge cleanup. Emptiness is NOT checked here: the folder still holds the
    # files that the moves earlier in this same plan will remove. The executor re-checks
    # `not any(src.iterdir())` at the moment of deletion and skips if anything remains.
    if item.document_type == "rmdir":
        if not src.exists():
            return []                       # already gone, nothing to do
        if not src.is_dir():
            errs.append("rmdir target is not a folder")
        if not _within(src, output_root):
            errs.append("folder outside allowed scope")
        return errs

    dest = Path(item.dest_path)

    if not src.exists():
        errs.append("source missing")
    # scope: destination must stay inside the allowed output root (no traversal)
    if not _within(dest, output_root):
        errs.append("destination escapes output scope")
    if ".." in Path(item.destination_folder).parts:
        errs.append("path traversal in destination")
    if dest.exists() and dest.resolve() != src.resolve():
        errs.append("destination already exists (would overwrite)")
    stem = dest.stem
    if stem.upper() in defaults.RESERVED_WINDOWS_NAMES:
        errs.append("reserved windows name")
    if any(c in defaults.ILLEGAL_NAME_CHARS for c in dest.name):
        errs.append("illegal characters in name")
    if len(str(dest)) > 259:
        errs.append("path too long")
    if src.resolve() == dest.resolve():
        errs.append("no-op (source == destination)")
    # recursive move: dest inside src (only relevant for dirs; guard anyway)
    if src.is_dir() and _within(dest, src):
        errs.append("recursive move")
    return errs


def validate(plan: Plan) -> dict[str, list[str]]:
    """Return {source_path: [errors]} for selected items only."""
    output_root = Path(plan.output_root)
    problems: dict[str, list[str]] = {}
    for item in plan.items:
        if not item.selected:
            continue
        errs = validate_item(item, output_root)
        if errs:
            problems[item.source_path] = errs
    return problems


def enough_space(plan: Plan) -> bool:
    """Move within same volume needs ~no extra space; cross-volume needs the sum.
    Conservative: just verify the output volume has some free space."""
    try:
        usage = os.statvfs(plan.output_root)  # POSIX
        return usage.f_bavail * usage.f_frsize > 0
    except (AttributeError, OSError):
        # Windows / no statvfs -> assume ok; move is same-volume rename in practice
        return True
