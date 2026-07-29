"""Folder similarity + merge planning. PRD 10.12, 10.13.

Finds folders that mean the same thing (`kerja` / `Work` / `works`) using normalized
names, a multilingual synonym table (id/en), and string similarity. Produces a merge
recommendation only - the user approves, the executor moves.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

from ..config import defaults

_NOISE = re.compile(r"[\s_\-()]+")

# canonical category -> aliases (Indonesian + English). PRD 10.12.
SYNONYMS: dict[str, set[str]] = {
    "Work": {"work", "works", "kerja", "pekerjaan", "kantor", "office", "professional",
             "client work", "freelance", "job", "proyek kerja"},
    "Academic": {"academic", "kuliah", "kampus", "college", "university", "school",
                 "sekolah", "study", "studi", "belajar", "courses", "kursus"},
    "Finance": {"finance", "keuangan", "financial", "money", "uang", "billing",
                "invoice", "invoices", "tagihan", "faktur", "payments", "pembayaran"},
    "Personal": {"personal", "pribadi", "private", "me", "diri", "saya"},
    "Media": {"media", "images", "gambar", "foto", "photos", "pictures", "pics",
              "screenshots", "tangkapan layar", "videos", "video"},
    "Archives": {"archive", "archives", "arsip", "backup", "backups", "old", "lama"},
    "Software": {"software", "apps", "aplikasi", "programs", "installer", "installers",
                 "setup", "tools"},
    "Uncategorized": {"misc", "other", "others", "lain", "lainnya", "unsorted",
                      "belum disortir", "temp", "tmp", "new folder", "folder baru"},
}

_ALIAS_TO_CANON = {a: canon for canon, aliases in SYNONYMS.items() for a in aliases}


@dataclass
class MergeGroup:
    recommended: str
    folders: list[Path] = field(default_factory=list)
    confidence: float = 0.0
    reason: str = ""

    def to_dict(self) -> dict:
        return {"recommended_folder": self.recommended,
                "folders": [str(p) for p in self.folders],
                "confidence": round(self.confidence, 2), "reason": self.reason}


@dataclass
class FolderPlan:
    root: str
    merges: list[MergeGroup] = field(default_factory=list)
    empty_folders: list[Path] = field(default_factory=list)
    preserved: list[Path] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "folders_to_merge": [m.to_dict() for m in self.merges],
            "folders_to_remove_empty": [str(p) for p in self.empty_folders],
            "folders_to_preserve": [str(p) for p in self.preserved],
        }


def normalize(name: str) -> str:
    return _NOISE.sub(" ", name.strip().lower())


def canonical_of(name: str) -> str | None:
    n = normalize(name)
    if n in _ALIAS_TO_CANON:
        return _ALIAS_TO_CANON[n]
    # singular/plural tolerance
    if n.endswith("s") and n[:-1] in _ALIAS_TO_CANON:
        return _ALIAS_TO_CANON[n[:-1]]
    return None


def list_subfolders(root: Path, excluded: set[str], max_depth: int = 2) -> list[Path]:
    out: list[Path] = []
    excl = {e.lower() for e in excluded}

    def walk(d: Path, depth: int) -> None:
        if depth > max_depth:
            return
        try:
            entries = list(d.iterdir())
        except OSError:
            return
        for e in entries:
            if not e.is_dir() or e.name.startswith(".") or e.is_symlink():
                continue
            if e.name.lower() in excl:
                continue
            out.append(e)
            walk(e, depth + 1)

    walk(root, 1)
    return out


def _file_count(d: Path) -> int:
    try:
        return sum(1 for p in d.rglob("*") if p.is_file())
    except OSError:
        return 0


def build(root: Path, excluded: set[str], similarity: float = 0.85,
          max_depth: int = 2) -> FolderPlan:
    root = Path(root).resolve()
    folders = list_subfolders(root, excluded, max_depth=max_depth)
    plan = FolderPlan(root=str(root))

    # empty folders (PRD 10.13 remove empty folder)
    plan.empty_folders = [d for d in folders if _file_count(d) == 0]
    candidates = [d for d in folders if d not in plan.empty_folders]

    # 1. synonym groups
    by_canon: dict[str, list[Path]] = {}
    leftover: list[Path] = []
    for d in candidates:
        canon = canonical_of(d.name)
        if canon:
            by_canon.setdefault(canon, []).append(d)
        else:
            leftover.append(d)

    for canon, group in by_canon.items():
        # a single folder already named exactly right is just preserved
        if len(group) < 2:
            if group and normalize(group[0].name) != canon.lower():
                plan.merges.append(MergeGroup(
                    recommended=canon, folders=list(group), confidence=0.8,
                    reason=f"'{group[0].name}' is a known alias of '{canon}'."))
            else:
                plan.preserved.extend(group)
            continue
        plan.merges.append(MergeGroup(
            recommended=canon, folders=sorted(group, key=lambda p: str(p)),
            confidence=0.95,
            reason="Folder names are multilingual aliases of the same category."))

    # 2. string-similarity groups among the leftovers
    used: set[Path] = set()
    for i, d in enumerate(leftover):
        if d in used:
            continue
        group = [d]
        for other in leftover[i + 1:]:
            if other in used:
                continue
            ratio = difflib.SequenceMatcher(None, normalize(d.name),
                                            normalize(other.name)).ratio()
            if ratio >= similarity:
                group.append(other)
                used.add(other)
        if len(group) > 1:
            used.add(d)
            best = max(group, key=lambda p: _file_count(p))
            plan.merges.append(MergeGroup(
                recommended=best.name, folders=sorted(group, key=lambda p: str(p)),
                confidence=0.75,
                reason="Folder names are near-identical after normalization."))
        else:
            plan.preserved.append(d)
    return plan


def to_move_plan(fplan: "FolderPlan", output_root: Path, remove_empty: bool = True):
    """Turn folder merges into a normal file-level Plan so the existing executor,
    validator and rollback handle them unchanged. PRD 10.13, 10.20.

    Each file inside a merged folder becomes a `move`; each source folder that ends
    up empty becomes an `rmdir` item (undo recreates it).
    """
    from .conflict_resolver import resolve
    from .file_plan import AUTO_READY, Plan, PlanItem

    root = Path(fplan.root)
    out = Path(output_root)
    plan = Plan(root=str(root), output_root=str(out), mode="folder-merge",
                created_at="", llm_backend="none", llm_model="")
    reserved: set[str] = set()

    for group in fplan.merges:
        target = out / group.recommended
        for src_dir in group.folders:
            src_dir = Path(src_dir)
            if src_dir.resolve() == target.resolve():
                continue                      # already the destination
            for f in sorted(src_dir.rglob("*")):
                if not f.is_file() or f.name.startswith("."):
                    continue
                rel_parent = f.parent.relative_to(src_dir)
                dest_dir = target / rel_parent
                final = resolve(dest_dir, f.name, reserved)
                plan.items.append(PlanItem(
                    source_path=str(f), current_name=f.name, suggested_name=final,
                    current_folder=str(f.parent.relative_to(root)),
                    destination_folder=str((Path(group.recommended) / rel_parent)),
                    dest_path=str(dest_dir / final),
                    category=group.recommended, subcategory=None,
                    document_type="folder-merge", confidence=group.confidence,
                    reason=group.reason, engine="folder-similarity",
                    status=AUTO_READY, selected=True,
                    original_suggested_name=final,
                    original_destination=str(Path(group.recommended) / rel_parent),
                ))

    if remove_empty:
        # every source folder AND its subfolders become removable once emptied;
        # deepest first so a parent is only removed after its children are gone
        candidates: set[Path] = {Path(d) for d in fplan.empty_folders}
        for group in fplan.merges:
            target = (out / group.recommended).resolve()
            for d in group.folders:
                d = Path(d)
                if d.resolve() == target:
                    continue
                candidates.add(d)
                candidates.update(p for p in d.rglob("*") if p.is_dir())
        for d in sorted(candidates, key=lambda p: len(p.parts), reverse=True):
            if d.resolve() == out.resolve() or not d.exists():
                continue
            plan.items.append(PlanItem(
                source_path=str(d), current_name=d.name, suggested_name=d.name,
                current_folder=str(d.relative_to(root)), destination_folder="",
                dest_path="", category="", subcategory=None,
                document_type="rmdir", confidence=1.0,
                reason="source folder is empty after the merge",
                engine="folder-similarity", status=AUTO_READY, selected=True,
            ))
    return plan


def tree_preview(root: Path, plan: FolderPlan) -> tuple[list[str], list[str]]:
    """(before, after) flat tree lines for the review screen. PRD 12.5."""
    before, after = [], []
    merged: dict[str, str] = {}
    for m in plan.merges:
        for f in m.folders:
            merged[str(f)] = m.recommended
    seen_after: set[str] = set()
    for d in sorted(set(list(merged) + [str(p) for p in plan.preserved]),
                    key=str.lower):
        rel = Path(d).relative_to(root)
        before.append(str(rel))
        target = merged.get(d, str(rel))
        if target not in seen_after:
            seen_after.add(target)
            after.append(target)
    for d in plan.empty_folders:
        before.append(f"{Path(d).relative_to(root)}  (empty)")
    return before, sorted(after, key=str.lower)
