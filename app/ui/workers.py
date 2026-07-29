"""Background workers so the UI stays responsive during analysis. PRD 19.2, 12.4.

Every long operation (scan, analyze, apply, undo, folder merge) runs on a QThread and
reports back through signals. Nothing here touches widgets directly.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QThread, Signal

from ..config.settings import Settings
from ..core import engine
from ..executor import operation_executor, rollback
from ..planner import folder_plan as fp
from ..planner.file_plan import Plan
from ..scanner import folder_scanner


class ScanWorker(QThread):
    done = Signal(object)          # Inventory
    failed = Signal(str)

    def __init__(self, folder: Path, settings: Settings, subfolders: bool):
        super().__init__()
        self.folder, self.settings, self.subfolders = folder, settings, subfolders

    def run(self) -> None:
        try:
            inv = folder_scanner.scan(self.folder, self.settings.excluded_dirs(),
                                      include_subfolders=self.subfolders)
            self.done.emit(inv)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class AnalyzeWorker(QThread):
    progress = Signal(str, int, int)     # filename, index, total
    done = Signal(object)                # Plan
    failed = Signal(str)

    def __init__(self, folder: Path, settings: Settings, mode: str,
                 output_root: Path | None = None):
        super().__init__()
        self.folder, self.settings, self.mode = folder, settings, mode
        self.output_root = output_root
        self._cancel = False
        self._paused = False

    def cancel(self) -> None:
        self._cancel = True
        self._paused = False          # never leave a cancelled run parked in the pause loop

    def set_paused(self, paused: bool) -> None:
        self._paused = paused

    @property
    def paused(self) -> bool:
        return self._paused

    def run(self) -> None:
        def cb(name: str, i: int, total: int) -> None:
            # Pause happens between files, so a file is never left half-processed.
            while self._paused and not self._cancel:
                self.msleep(120)
            if self._cancel:
                raise InterruptedError("cancelled")
            self.progress.emit(name, i, total)

        try:
            plan = engine.build_plan(self.folder, self.settings, mode=self.mode,
                                     output_root=self.output_root, progress=cb)
            self.done.emit(plan)
        except InterruptedError:
            self.failed.emit("Analysis cancelled.")
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class ApplyWorker(QThread):
    done = Signal(object)          # ExecResult
    failed = Signal(str)

    def __init__(self, plan: Plan):
        super().__init__()
        self.plan = plan

    def run(self) -> None:
        try:
            from ..classification import corrections
            selected = [i for i in self.plan.items if i.selected]
            corrections.capture(selected)
            res = operation_executor.execute(self.plan, self.plan.llm_model,
                                             self.plan.llm_backend)
            self.done.emit(res)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class UndoWorker(QThread):
    done = Signal(object)          # UndoResult
    failed = Signal(str)

    def __init__(self, session_id: str):
        super().__init__()
        self.session_id = session_id

    def run(self) -> None:
        try:
            self.done.emit(rollback.undo_session(self.session_id))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class FolderScanWorker(QThread):
    """Folder similarity analysis (PRD 10.12)."""
    done = Signal(object)          # FolderPlan
    failed = Signal(str)

    def __init__(self, folder: Path, settings: Settings, depth: int = 2):
        super().__init__()
        self.folder, self.settings, self.depth = folder, settings, depth

    def run(self) -> None:
        try:
            self.done.emit(fp.build(self.folder, self.settings.excluded_dirs(),
                                    max_depth=self.depth))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))
