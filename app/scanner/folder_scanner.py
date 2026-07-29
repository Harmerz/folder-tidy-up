"""Folder scanner + inventory. PRD 10.1, 12.3."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..config import defaults
from .file_detector import Detection, detect


@dataclass
class FileItem:
    path: Path
    name: str
    ext: str
    size: int
    created_at: float
    modified_at: float
    detection: Detection
    supported: bool


@dataclass
class Inventory:
    root: Path
    files: list[FileItem] = field(default_factory=list)
    empty_dirs: list[Path] = field(default_factory=list)
    skipped_dirs: list[Path] = field(default_factory=list)

    @property
    def total_files(self) -> int:
        return len(self.files)

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)

    def by_extension(self) -> dict[str, int]:
        return dict(Counter(f.ext or "<none>" for f in self.files))

    def analyzable(self) -> list[FileItem]:
        return [f for f in self.files if f.supported and f.detection.readable
                and not f.detection.empty]

    def flagged(self) -> list[FileItem]:
        return [f for f in self.files
                if f.detection.mismatch or not f.detection.readable or f.detection.empty]


def scan(root: Path, excluded: set[str], include_subfolders: bool = False,
         follow_symlinks: bool = False) -> Inventory:
    root = Path(root).resolve()
    inv = Inventory(root=root)
    if not root.is_dir():
        raise NotADirectoryError(f"Not a folder: {root}")

    def handle_dir(d: Path, recurse: bool) -> None:
        try:
            entries = list(d.iterdir())
        except OSError:
            inv.skipped_dirs.append(d)
            return
        has_visible = False
        for e in entries:
            name = e.name
            if name.startswith("."):            # hidden by default (PRD 10.1)
                continue
            if e.is_symlink() and not follow_symlinks:   # PRD 10.1 / 18.8
                continue
            if e.is_dir():
                has_visible = True
                if name in excluded or name.lower() in {x.lower() for x in excluded}:
                    inv.skipped_dirs.append(e)
                    continue
                if recurse:
                    handle_dir(e, recurse=True)
            elif e.is_file():
                has_visible = True
                _add_file(inv, e)
        if not has_visible:
            inv.empty_dirs.append(d)

    handle_dir(root, recurse=include_subfolders)
    return inv


def _add_file(inv: Inventory, p: Path) -> None:
    try:
        st = p.stat()
    except OSError:
        return
    ext = p.suffix.lower()
    det = detect(p)
    inv.files.append(FileItem(
        path=p, name=p.name, ext=ext, size=st.st_size,
        created_at=getattr(st, "st_ctime", 0.0), modified_at=st.st_mtime,
        detection=det, supported=ext in defaults.SUPPORTED_EXTS,
    ))
