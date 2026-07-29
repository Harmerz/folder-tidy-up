"""Execute a validated plan. Records every op for rollback. PRD 10.20, 18.9, 18.13."""
from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from ..database import repository as repo
from ..planner.file_plan import Plan, PlanItem


@dataclass
class ExecResult:
    session_id: str
    renamed: int = 0
    moved: int = 0
    folders_created: int = 0
    folders_removed: int = 0
    skipped: int = 0
    failed: int = 0
    errors: list[str] = None

    def __post_init__(self):
        if self.errors is None:
            self.errors = []


def _op_type(item: PlanItem) -> str:
    if item.document_type == "rmdir":          # folder-merge cleanup (PRD 10.13)
        return "rmdir"
    renamed = item.current_name != item.suggested_name
    src_parent = Path(item.source_path).parent.resolve()
    dst_parent = Path(item.dest_path).parent.resolve()
    moved = src_parent != dst_parent
    if renamed and moved:
        return "move_and_rename"
    if moved:
        return "move"
    if renamed:
        return "rename"
    return "noop"


def execute(plan: Plan, model: str, backend: str) -> ExecResult:
    selected = [it for it in plan.items if it.selected]
    sid = repo.create_session(plan.root, plan.output_root, plan.mode,
                              model, backend, len(selected))
    res = ExecResult(session_id=sid)
    seq = 0
    made_dirs: set[str] = set()

    for item in selected:
        src = Path(item.source_path)
        dest = Path(item.dest_path)
        op_type = _op_type(item)
        if op_type == "noop":
            res.skipped += 1
            continue
        if op_type == "rmdir":
            # only ever remove a directory we just emptied - never recursive delete
            try:
                if src.is_dir() and not any(src.iterdir()):
                    src.rmdir()
                    seq += 1
                    repo.record_operation(sid, "rmdir", str(src), "", "completed", seq)
                    res.folders_removed += 1
                else:
                    res.skipped += 1
            except Exception as e:  # noqa: BLE001
                res.failed += 1
                res.errors.append(f"{item.current_name}: {e}")
                seq += 1
                repo.record_operation(sid, "rmdir", str(src), "", "failed", seq, str(e))
            continue
        try:
            parent = dest.parent
            if not parent.exists():
                parent.mkdir(parents=True, exist_ok=True)
                key = str(parent).lower()
                if key not in made_dirs:
                    made_dirs.add(key)
                    seq += 1
                    repo.record_operation(sid, "mkdir", "", str(parent), "completed", seq)
                    res.folders_created += 1
            if dest.exists():
                raise FileExistsError("destination appeared before move")
            shutil.move(str(src), str(dest))    # atomic within volume
            seq += 1
            repo.record_operation(sid, op_type, str(src), str(dest), "completed", seq)
            if op_type == "rename":
                res.renamed += 1
            else:
                res.moved += 1
        except Exception as e:  # noqa: BLE001
            res.failed += 1
            res.errors.append(f"{item.current_name}: {e}")
            seq += 1
            repo.record_operation(sid, op_type, str(src), str(dest), "failed", seq, str(e))

    status = "completed" if res.failed == 0 else "completed_with_errors"
    repo.finish_session(sid, status, res.renamed + res.moved, res.failed)
    return res
