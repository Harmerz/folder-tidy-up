"""PySide6 desktop UI. PRD 12 (screens), 11.2 (flow), 22 (accessibility).

Thin layer over `app.core.engine` - the UI never performs file operations itself, it
collects choices, shows the plan, and hands approved work to the executor.

Screens (QStackedWidget pages), matching PRD 12:
    0 Home            folder picker, mode, options, model + GPU status
    1 Inventory       counts, extension breakdown, flagged files
    2 Progress        current file, counts, cancel
    3 Review          Files tab (editable table) + Folder Structure tab (before/after)
    4 Summary         execution results + Undo
    5 Settings        .env-backed configuration
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QProgressBar, QPushButton, QSplitter, QStackedWidget, QTabWidget, QTableWidget,
    QTableWidgetItem, QTextEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ..config import defaults
from ..config.settings import ENV_PATH, Settings, set_env_values
from ..core import gpu
from ..database import repository as repo
from ..llm.client import LLMClient
from ..planner import file_plan, folder_plan as fp, validator
from . import recent, workers

HOME, INVENTORY, PROGRESS, REVIEW, SUMMARY, SETTINGS, RULES = range(7)

# status -> (symbol, text). Symbols so status is never colour-only (PRD 22.3).
STATUS_MARK = {
    file_plan.AUTO_READY: "[+]",
    file_plan.NEEDS_REVIEW: "[?]",
    file_plan.LEAVE: "[-]",
    file_plan.FLAGGED: "[!]",
}


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Local AI File Organizer")
        self.resize(1100, 720)

        self.settings = Settings.load()
        self.folder: Path | None = None
        self.inventory = None
        self.plan = None
        self.folder_plan = None
        self.last_session = ""
        self.worker = None

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        for page in (self._home(), self._inventory(), self._progress(),
                     self._review(), self._summary(), self._settings(), self._rules()):
            self.stack.addWidget(page)

        self._menus()
        self.statusBar().showMessage("Local-first: files are analyzed on this machine.")
        self._refresh_status()
        self._refresh_recent()

    # ------------------------------------------------------------------ menus
    def _menus(self) -> None:
        bar = self.menuBar()
        m = bar.addMenu("&File")
        act_open = QAction("&Choose Folder...", self, shortcut=QKeySequence.Open)
        act_open.triggered.connect(self._choose_folder)
        m.addAction(act_open)
        act_settings = QAction("&Settings", self, shortcut="Ctrl+,")
        act_settings.triggered.connect(lambda: self.stack.setCurrentIndex(SETTINGS))
        m.addAction(act_settings)
        m.addSeparator()
        act_quit = QAction("&Quit", self, shortcut=QKeySequence.Quit)
        act_quit.triggered.connect(self.close)
        m.addAction(act_quit)

        h = bar.addMenu("&Help")
        act_about = QAction("&About", self)
        act_about.triggered.connect(lambda: QMessageBox.information(
            self, "About",
            "Local AI File Organizer\n\n"
            "AI proposes, user approves, Python executes.\n"
            "Nothing changes until you press Apply. Every apply is undoable."))
        h.addAction(act_about)

    # ------------------------------------------------------------------- home
    def _home(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        title = QLabel("<h2>Local AI File Organizer</h2>"
                       "<p>AI proposes, you approve, Python executes. "
                       "Nothing changes until you press Apply.</p>")
        title.setWordWrap(True)
        lay.addWidget(title)

        pick = QGroupBox("1. Choose a folder")
        pv = QVBoxLayout(pick)
        pl = QHBoxLayout()
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("No folder selected")
        self.folder_edit.setToolTip("The only folder the app is allowed to touch.")
        self.folder_edit.textChanged.connect(self._folder_typed)
        btn = QPushButton("Browse...")
        btn.clicked.connect(self._choose_folder)
        pl.addWidget(self.folder_edit, 1)
        pl.addWidget(btn)
        pv.addLayout(pl)

        quick = QHBoxLayout()
        self.btn_downloads = QPushButton("Organize Downloads")
        self.btn_downloads.setToolTip("Jump straight to your Downloads folder.")
        self.btn_downloads.clicked.connect(self._pick_downloads)
        quick.addWidget(self.btn_downloads)
        quick.addWidget(QLabel("Recent:"))
        self.recent_box = QComboBox()
        self.recent_box.setToolTip("Folders you organized before.")
        self.recent_box.activated.connect(self._pick_recent)
        quick.addWidget(self.recent_box, 1)
        pv.addLayout(quick)
        lay.addWidget(pick)

        opts = QGroupBox("2. Mode and options")
        ol = QFormLayout(opts)
        self.mode_box = QComboBox()
        self.mode_box.addItems(["quick", "deep", "rename"])
        self.mode_box.setToolTip("quick: top level. deep: include subfolders. "
                                 "rename: rename in place, never move.")
        self.chk_sub = QCheckBox("Include subfolders")
        self.chk_ocr = QCheckBox("Use OCR on screenshots and scans")
        self.chk_vision = QCheckBox("Use vision model for unclear images")
        self.chk_sub.setChecked(self.settings.include_subfolders)
        self.chk_ocr.setChecked(self.settings.use_ocr)
        self.chk_vision.setChecked(self.settings.use_vision)
        ol.addRow("Mode", self.mode_box)
        ol.addRow("", self.chk_sub)
        ol.addRow("", self.chk_ocr)
        ol.addRow("", self.chk_vision)
        lay.addWidget(opts)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.RichText)
        lay.addWidget(self.status_label)

        row = QHBoxLayout()
        self.btn_scan = QPushButton("Scan Folder")
        self.btn_scan.setDefault(True)
        self.btn_scan.clicked.connect(self._scan)
        self.btn_scan.setEnabled(False)
        row.addWidget(self.btn_scan)
        b_settings = QPushButton("Settings")
        b_settings.clicked.connect(lambda: self.stack.setCurrentIndex(SETTINGS))
        row.addWidget(b_settings)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    def _refresh_status(self) -> None:
        s = self.settings
        backend = s.llm.backend
        if backend == "local":
            model = f"local (Ollama) - {s.llm.local_model}"
        elif backend == "url":
            model = f"URL API - {s.llm.url_model}"
        else:
            model = "none - offline heuristic (low confidence, nothing auto-applies)"
        info = gpu.detect()
        if backend == "local":
            g = (f"{info.devices[0]['name']} ({info.total_vram_mb} MB)"
                 if info.available else "no GPU detected - Ollama will use the CPU")
            if s.llm.num_gpu == 0:
                g += " - offload disabled (ORGANIZER_NUM_GPU=0)"
        else:
            g = "not used by this backend"
        self.status_label.setText(
            f"<b>Model:</b> {model}<br>"
            f"<b>GPU:</b> {g}<br>"
            f"<b>Privacy:</b> analysis runs on this machine; nothing is uploaded."
        )

    def _choose_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose a folder to organize")
        if d:
            self._set_folder(Path(d))

    def _set_folder(self, folder: Path) -> None:
        self.folder = folder
        self.folder_edit.setText(str(folder))
        self.btn_scan.setEnabled(folder.is_dir())
        self.stack.setCurrentIndex(HOME)

    def _folder_typed(self, text: str) -> None:
        """Allow pasting a path straight into the box."""
        p = Path(text.strip('" '))
        self.folder = p if p.is_dir() else None
        self.btn_scan.setEnabled(p.is_dir())

    def _pick_downloads(self) -> None:
        d = recent.downloads_folder()
        if d is None:
            QMessageBox.information(self, "Not found", "No Downloads folder on this account.")
            return
        self._set_folder(d)

    def _pick_recent(self, index: int) -> None:
        path = self.recent_box.itemData(index)
        if path:
            self._set_folder(Path(path))

    def _refresh_recent(self) -> None:
        self.recent_box.clear()
        items = recent.load()
        if not items:
            self.recent_box.addItem("(none yet)", None)
            self.recent_box.setEnabled(False)
            return
        self.recent_box.setEnabled(True)
        for p in items:
            self.recent_box.addItem(Path(p).name + f"  —  {p}", p)

    # -------------------------------------------------------------- inventory
    def _inventory(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("<h3>Inventory</h3>"))
        self.inv_summary = QLabel()
        self.inv_summary.setWordWrap(True)
        lay.addWidget(self.inv_summary)
        self.inv_table = QTableWidget(0, 2)
        self.inv_table.setHorizontalHeaderLabels(["Extension", "Files"])
        self.inv_table.horizontalHeader().setStretchLastSection(True)
        self.inv_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        lay.addWidget(self.inv_table, 1)
        self.inv_flagged = QTextEdit()
        self.inv_flagged.setReadOnly(True)
        self.inv_flagged.setMaximumHeight(120)
        lay.addWidget(QLabel("Files needing review before analysis:"))
        lay.addWidget(self.inv_flagged)

        row = QHBoxLayout()
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(HOME))
        self.btn_analyze = QPushButton("Analyze (no changes yet)")
        self.btn_analyze.setDefault(True)
        self.btn_analyze.clicked.connect(self._analyze)
        row.addWidget(back)
        row.addWidget(self.btn_analyze)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _scan(self) -> None:
        if not self.folder:
            return
        self._sync_settings_from_home()
        self.btn_scan.setEnabled(False)
        self.worker = workers.ScanWorker(self.folder, self.settings, self.chk_sub.isChecked())
        self.worker.done.connect(self._scan_done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    def _sync_settings_from_home(self) -> None:
        self.settings.include_subfolders = self.chk_sub.isChecked()
        self.settings.use_ocr = self.chk_ocr.isChecked()
        self.settings.use_vision = self.chk_vision.isChecked()

    def _scan_done(self, inv) -> None:
        self.btn_scan.setEnabled(True)
        self.inventory = inv
        recent.add(inv.root)
        self._refresh_recent()
        self.inv_summary.setText(
            f"<b>{inv.total_files}</b> files &middot; "
            f"<b>{inv.total_size / 1e6:.2f} MB</b> &middot; "
            f"<b>{len(inv.analyzable())}</b> will be analyzed &middot; "
            f"<b>{len(inv.skipped_dirs)}</b> folders skipped by exclusion rules")
        rows = sorted(inv.by_extension().items(), key=lambda x: -x[1])
        self.inv_table.setRowCount(len(rows))
        for r, (ext, n) in enumerate(rows):
            self.inv_table.setItem(r, 0, QTableWidgetItem(ext))
            self.inv_table.setItem(r, 1, QTableWidgetItem(str(n)))
        flagged = inv.flagged()
        self.inv_flagged.setPlainText(
            "\n".join(f"[!] {f.name}: "
                      f"{f.detection.note or ('empty file' if f.detection.empty else 'unreadable')}"
                      for f in flagged) or "None.")
        self.stack.setCurrentIndex(INVENTORY)

    # --------------------------------------------------------------- progress
    def _progress(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("<h3>Analyzing</h3>"))
        self.prog_bar = QProgressBar()
        self.prog_label = QLabel("Starting...")
        self.prog_label.setWordWrap(True)
        lay.addWidget(self.prog_bar)
        lay.addWidget(self.prog_label)
        lay.addWidget(QLabel("No file has been changed. This step only builds a plan."))
        row = QHBoxLayout()
        self.btn_pause = QPushButton("Pause")
        self.btn_pause.setToolTip("Pauses between files - a file is never left half done.")
        self.btn_pause.clicked.connect(self._toggle_pause)
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self._cancel_analysis)
        row.addWidget(self.btn_pause)
        row.addWidget(btn_cancel)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    def _toggle_pause(self) -> None:
        if not isinstance(self.worker, workers.AnalyzeWorker):
            return
        now_paused = not self.worker.paused
        self.worker.set_paused(now_paused)
        self.btn_pause.setText("Resume" if now_paused else "Pause")
        if now_paused:
            self.prog_label.setText(self.prog_label.text() + "   [paused]")

    def _analyze(self) -> None:
        if not self.folder:
            return
        self._sync_settings_from_home()
        self.prog_bar.setValue(0)
        self.prog_label.setText("Starting...")
        self.btn_pause.setText("Pause")
        self.stack.setCurrentIndex(PROGRESS)
        self.worker = workers.AnalyzeWorker(self.folder, self.settings,
                                            self.mode_box.currentText())
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(self._analyze_done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    def _cancel_analysis(self) -> None:
        if isinstance(self.worker, workers.AnalyzeWorker):
            self.worker.cancel()

    def _on_progress(self, name: str, i: int, total: int) -> None:
        self.prog_bar.setMaximum(max(1, total))
        self.prog_bar.setValue(i)
        self.prog_label.setText(f"{i} / {total} — {name}")

    # ----------------------------------------------------------------- review
    def _review(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("<h3>Review the plan</h3>"))
        self.review_hint = QLabel()
        self.review_hint.setWordWrap(True)
        lay.addWidget(self.review_hint)

        tabs = QTabWidget()
        # --- Files tab ---
        files = QWidget()
        fl = QVBoxLayout(files)

        filt = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name, destination or reason...")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        self.filter_status = QComboBox()
        self.filter_status.addItem("All statuses", "")
        for st in (file_plan.AUTO_READY, file_plan.NEEDS_REVIEW,
                   file_plan.LEAVE, file_plan.FLAGGED):
            self.filter_status.addItem(f"{STATUS_MARK[st]} {st}", st)
        self.filter_status.currentIndexChanged.connect(self._apply_filter)
        self.filter_selected = QCheckBox("Only ticked")
        self.filter_selected.stateChanged.connect(self._apply_filter)
        filt.addWidget(self.search, 1)
        filt.addWidget(self.filter_status)
        filt.addWidget(self.filter_selected)
        fl.addLayout(filt)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["Use", "Status", "Conf.", "Current name", "Suggested name",
             "Destination", "Reason / note"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setToolTip("Edit the suggested name or destination before applying. "
                              "Your edits are remembered for future runs.")
        self.table.itemSelectionChanged.connect(self._show_preview)

        # preview pane: what the app actually read from the selected file (PRD 10.17)
        split = QSplitter(Qt.Horizontal)
        split.addWidget(self.table)
        prev = QWidget()
        pv = QVBoxLayout(prev)
        pv.setContentsMargins(6, 0, 0, 0)
        pv.addWidget(QLabel("<b>What the app read</b>"))
        self.preview_thumb = QLabel()
        self.preview_thumb.setAlignment(Qt.AlignCenter)
        self.preview_thumb.setMinimumHeight(10)
        pv.addWidget(self.preview_thumb)
        self.preview_text = QTextEdit()
        self.preview_text.setReadOnly(True)
        self.preview_text.setPlaceholderText("Select a row to see its extracted text.")
        pv.addWidget(self.preview_text, 1)
        b_open = QPushButton("Open containing folder")
        b_open.clicked.connect(self._open_location)
        pv.addWidget(b_open)
        split.addWidget(prev)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        fl.addWidget(split, 1)

        row = QHBoxLayout()
        for label, fn in (("Select all auto-ready", self._select_auto),
                          ("Select all", lambda: self._select_all(True)),
                          ("Clear selection", lambda: self._select_all(False)),
                          ("Tick highlighted", lambda: self._tick_highlighted(True)),
                          ("Untick highlighted", lambda: self._tick_highlighted(False))):
            b = QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        fl.addLayout(row)

        # batch edit: one destination for every highlighted row (PRD 10.17)
        batch = QHBoxLayout()
        batch.addWidget(QLabel("Send highlighted rows to:"))
        self.batch_dest = QComboBox()
        self.batch_dest.setEditable(True)
        self.batch_dest.setToolTip("Pick or type a destination, then apply it to every "
                                   "highlighted row at once.")
        for cat, subs in defaults.DEFAULT_TAXONOMY.items():
            self.batch_dest.addItem(cat)
            for s in subs:
                self.batch_dest.addItem(f"{cat}/{s}")
        b_batch = QPushButton("Apply to highlighted")
        b_batch.clicked.connect(self._batch_destination)
        batch.addWidget(self.batch_dest, 1)
        batch.addWidget(b_batch)
        fl.addLayout(batch)
        tabs.addTab(files, "Files")

        # --- Folder structure tab ---
        folders = QWidget()
        gl = QVBoxLayout(folders)
        gl.addWidget(QLabel("Folders that appear to mean the same thing (PRD 10.12). "
                            "Merging moves the files and is undoable."))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Before", "After"])
        gl.addWidget(self.tree)
        grow = QHBoxLayout()
        b_find = QPushButton("Find similar folders")
        b_find.clicked.connect(self._find_folders)
        self.btn_merge = QPushButton("Apply folder merge")
        self.btn_merge.setEnabled(False)
        self.btn_merge.clicked.connect(self._apply_merge)
        grow.addWidget(b_find)
        grow.addWidget(self.btn_merge)
        grow.addStretch(1)
        gl.addLayout(grow)
        tabs.addTab(folders, "Folder Structure")

        # --- Duplicates & versions tab (advisory only, PRD 10.14, 10.15) ---
        dups = QWidget()
        dl = QVBoxLayout(dups)
        dl.addWidget(QLabel(
            "Files the analysis flagged as duplicates or as members of a version family. "
            "<b>Nothing here is ever deleted automatically</b> - review and decide."))
        self.dup_tree = QTreeWidget()
        self.dup_tree.setHeaderLabels(["File", "Finding"])
        self.dup_tree.setToolTip("Double-click a row to jump to it in the Files tab.")
        self.dup_tree.itemDoubleClicked.connect(self._jump_to_file)
        dl.addWidget(self.dup_tree)
        self.dup_tabs = tabs
        tabs.addTab(dups, "Duplicates && Versions")
        lay.addWidget(tabs, 1)

        bottom = QHBoxLayout()
        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(INVENTORY))
        self.btn_apply = QPushButton("Apply Changes")
        self.btn_apply.setDefault(True)
        self.btn_apply.clicked.connect(self._apply)
        bottom.addWidget(back)
        bottom.addWidget(self.btn_apply)
        bottom.addStretch(1)
        lay.addLayout(bottom)
        return w

    def _analyze_done(self, plan) -> None:
        self.plan = plan
        counts: dict[str, int] = {}
        for it in plan.items:
            counts[it.status] = counts.get(it.status, 0) + 1
        engine_note = plan.llm_backend + (f" ({plan.llm_model})" if plan.llm_model else "")
        self.review_hint.setText(
            f"{len(plan.items)} files analyzed with <b>{engine_note}</b>. "
            + " &middot; ".join(f"{STATUS_MARK.get(k, '')} {k}: {v}"
                                for k, v in sorted(counts.items()))
            + "<br>Only ticked rows are applied. Nothing has changed yet.")
        self._fill_table(plan)
        self._fill_duplicates(plan)
        self.search.clear()
        self.filter_status.setCurrentIndex(0)
        self.filter_selected.setChecked(False)
        self._apply_filter()
        self.stack.setCurrentIndex(REVIEW)

    def _fill_table(self, plan) -> None:
        self.table.setRowCount(len(plan.items))
        for r, it in enumerate(plan.items):
            chk = QTableWidgetItem()
            chk.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            chk.setCheckState(Qt.Checked if it.selected else Qt.Unchecked)
            self.table.setItem(r, 0, chk)

            status = QTableWidgetItem(f"{STATUS_MARK.get(it.status, '')} {it.status}")
            status.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(r, 1, status)

            conf = QTableWidgetItem(f"{it.confidence:.2f}")
            conf.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.table.setItem(r, 2, conf)

            cur = QTableWidgetItem(it.current_name)
            cur.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            cur.setToolTip(it.source_path)
            self.table.setItem(r, 3, cur)

            # editable columns (PRD 7.9 manual editing)
            self.table.setItem(r, 4, QTableWidgetItem(it.suggested_name))
            self.table.setItem(r, 5, QTableWidgetItem(it.destination_folder))

            note = QTableWidgetItem(" | ".join(x for x in (it.reason, it.note) if x))
            note.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            note.setToolTip(note.text())
            self.table.setItem(r, 6, note)
        self.table.resizeColumnsToContents()

    def _apply_filter(self) -> None:
        """Hide rows that do not match the search box / status / ticked filter."""
        if not self.plan:
            return
        needle = self.search.text().strip().lower()
        want_status = self.filter_status.currentData() or ""
        only_ticked = self.filter_selected.isChecked()
        shown = 0
        for r, it in enumerate(self.plan.items):
            hay = " ".join((it.current_name, it.suggested_name, it.destination_folder,
                            it.reason, it.note)).lower()
            ok = (not needle or needle in hay)
            if ok and want_status:
                ok = it.status == want_status
            if ok and only_ticked:
                ok = self.table.item(r, 0).checkState() == Qt.Checked
            self.table.setRowHidden(r, not ok)
            shown += int(ok)
        self.statusBar().showMessage(f"Showing {shown} of {len(self.plan.items)} files")

    def _current_item(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        r = rows[0].row() if rows else self.table.currentRow()
        if self.plan and 0 <= r < len(self.plan.items):
            return self.plan.items[r]
        return None

    def _show_preview(self) -> None:
        """Show the extracted text / thumbnail for the selected row (PRD 10.17)."""
        it = self._current_item()
        self.preview_thumb.clear()
        if it is None:
            self.preview_text.clear()
            return
        src = Path(it.source_path)
        header = (f"{it.current_name}\n"
                  f"confidence {it.confidence:.2f} · {it.status} · via {it.engine}\n"
                  f"{it.reason or '(no reason given)'}\n"
                  + (f"note: {it.note}\n" if it.note else "")
                  + "-" * 40 + "\n")
        if src.suffix.lower() in defaults.IMAGE_EXTS:
            pix = QPixmap(str(src))
            if not pix.isNull():
                self.preview_thumb.setPixmap(
                    pix.scaled(360, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        try:
            from ..extractors import dispatch
            data = dispatch.extract(src, use_ocr=False)
            body = (data.get("text") or "").strip() or "(no text could be extracted)"
        except Exception as e:  # noqa: BLE001
            body = f"(could not read this file: {e})"
        self.preview_text.setPlainText(header + body[:4000])

    def _open_location(self) -> None:
        it = self._current_item()
        if it is None:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(it.source_path).parent)))

    def _fill_duplicates(self, plan) -> None:
        """Group the duplicate / version flags the analysis already produced."""
        self.dup_tree.clear()
        dups = [it for it in plan.items if it.duplicate_of]
        families: dict[str, list] = {}
        for it in plan.items:
            if it.version_group:
                families.setdefault(it.version_group, []).append(it)
        families = {k: v for k, v in families.items() if len(v) > 1}

        if dups:
            top = QTreeWidgetItem([f"Duplicates ({len(dups)})", ""])
            for it in dups:
                child = QTreeWidgetItem([it.current_name, it.duplicate_of])
                child.setData(0, Qt.UserRole, it.source_path)
                child.setToolTip(1, it.duplicate_of)
                top.addChild(child)
            self.dup_tree.addTopLevelItem(top)
            top.setExpanded(True)

        for base, items in sorted(families.items()):
            top = QTreeWidgetItem([f"Version family: {base}", f"{len(items)} files"])
            for it in items:
                child = QTreeWidgetItem([it.current_name, f"-> {it.suggested_name}"])
                child.setData(0, Qt.UserRole, it.source_path)
                top.addChild(child)
            self.dup_tree.addTopLevelItem(top)
            top.setExpanded(True)

        if not dups and not families:
            self.dup_tree.addTopLevelItem(
                QTreeWidgetItem(["No duplicates or version families found", ""]))
        self.dup_tree.resizeColumnToContents(0)

    def _jump_to_file(self, item, _column: int) -> None:
        """Double-click in the duplicates tree selects that file in the Files tab."""
        path = item.data(0, Qt.UserRole)
        if not path or not self.plan:
            return
        for r, it in enumerate(self.plan.items):
            if it.source_path == path:
                self.dup_tabs.setCurrentIndex(0)
                self.table.setRowHidden(r, False)
                self.table.selectRow(r)
                self.table.scrollToItem(self.table.item(r, 0))
                return

    def _highlighted_rows(self) -> list[int]:
        model = self.table.selectionModel()
        if not model:
            return []
        return [i.row() for i in model.selectedRows() if not self.table.isRowHidden(i.row())]

    def _tick_highlighted(self, on: bool) -> None:
        for r in self._highlighted_rows():
            self.table.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)
        self._apply_filter()

    def _batch_destination(self) -> None:
        """Apply one destination to every highlighted row and tick them."""
        dest = self.batch_dest.currentText().strip().strip("/")
        rows = self._highlighted_rows()
        if not dest:
            QMessageBox.information(self, "No destination", "Choose or type a destination.")
            return
        if not rows:
            QMessageBox.information(self, "Nothing highlighted",
                                    "Highlight one or more rows in the table first.")
            return
        for r in rows:
            self.table.item(r, 5).setText(dest)
            self.table.item(r, 0).setCheckState(Qt.Checked)
        self.statusBar().showMessage(f"{len(rows)} row(s) sent to {dest}")

    def _select_all(self, on: bool) -> None:
        for r in range(self.table.rowCount()):
            self.table.item(r, 0).setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _select_auto(self) -> None:
        for r, it in enumerate(self.plan.items):
            self.table.item(r, 0).setCheckState(
                Qt.Checked if it.status == file_plan.AUTO_READY else Qt.Unchecked)

    def _harvest_table(self) -> None:
        """Copy user edits from the table back into the plan (PRD 7.9, 10.25)."""
        out = Path(self.plan.output_root)
        for r, it in enumerate(self.plan.items):
            it.selected = self.table.item(r, 0).checkState() == Qt.Checked
            name = self.table.item(r, 4).text().strip()
            dest = self.table.item(r, 5).text().strip()
            if name and name != it.suggested_name:
                it.suggested_name = name
            if dest != it.destination_folder:
                it.destination_folder = dest
            it.dest_path = str(out / it.destination_folder / it.suggested_name)

    # ------------------------------------------------------------ apply / undo
    def _apply(self) -> None:
        if not self.plan:
            return
        self._harvest_table()
        selected = [i for i in self.plan.items if i.selected]
        if not selected:
            QMessageBox.information(self, "Nothing selected",
                                    "Tick at least one row to apply.")
            return
        problems = validator.validate(self.plan)
        if problems:
            lines = "\n".join(f"- {Path(s).name}: {', '.join(e)}"
                              for s, e in list(problems.items())[:12])
            ans = QMessageBox.question(
                self, "Some items cannot be applied",
                f"{len(problems)} item(s) failed validation and will be skipped:\n\n"
                f"{lines}\n\nContinue with the rest?")
            if ans != QMessageBox.Yes:
                return
            bad = set(problems)
            for it in self.plan.items:
                if it.source_path in bad:
                    it.selected = False
            selected = [i for i in self.plan.items if i.selected]
            if not selected:
                return

        ans = QMessageBox.question(
            self, "Apply changes",
            f"Apply {len(selected)} change(s)?\n\n"
            f"Files are never overwritten and the whole session can be undone.")
        if ans != QMessageBox.Yes:
            return
        self.btn_apply.setEnabled(False)
        self.worker = workers.ApplyWorker(self.plan)
        self.worker.done.connect(self._apply_done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    def _summary(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("<h3>Done</h3>"))
        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        lay.addWidget(self.summary_label)
        self.summary_errors = QTextEdit()
        self.summary_errors.setReadOnly(True)
        lay.addWidget(self.summary_errors, 1)
        row = QHBoxLayout()
        self.btn_undo = QPushButton("Undo this session")
        self.btn_undo.clicked.connect(self._undo)
        home = QPushButton("Back to start")
        home.clicked.connect(lambda: self.stack.setCurrentIndex(HOME))
        row.addWidget(self.btn_undo)
        row.addWidget(home)
        row.addStretch(1)
        lay.addLayout(row)
        return w

    def _apply_done(self, res) -> None:
        self.btn_apply.setEnabled(True)
        self.last_session = res.session_id
        self.summary_label.setText(
            f"renamed <b>{res.renamed}</b> &middot; moved <b>{res.moved}</b> &middot; "
            f"folders created <b>{res.folders_created}</b> &middot; "
            f"folders removed <b>{getattr(res, 'folders_removed', 0)}</b> &middot; "
            f"skipped <b>{res.skipped}</b> &middot; failed <b>{res.failed}</b>")
        self.summary_errors.setPlainText("\n".join(res.errors) or "No errors.")
        self.btn_undo.setEnabled(True)
        self.stack.setCurrentIndex(SUMMARY)

    def _undo(self) -> None:
        if not self.last_session:
            return
        if QMessageBox.question(self, "Undo",
                                "Move every file back to where it was?") != QMessageBox.Yes:
            return
        self.btn_undo.setEnabled(False)
        self.worker = workers.UndoWorker(self.last_session)
        self.worker.done.connect(self._undo_done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    def _undo_done(self, res) -> None:
        self.summary_label.setText(
            f"Undone. restored <b>{res.restored}</b> &middot; "
            f"folders removed <b>{res.dirs_removed}</b> &middot; "
            f"folders recreated <b>{res.dirs_recreated}</b> &middot; "
            f"skipped <b>{res.skipped}</b>")
        self.summary_errors.setPlainText("\n".join(res.errors) or "No errors.")

    # ------------------------------------------------------------ folder merge
    def _find_folders(self) -> None:
        if not self.folder:
            QMessageBox.information(self, "No folder", "Choose a folder first.")
            return
        self.worker = workers.FolderScanWorker(self.folder, self.settings)
        self.worker.done.connect(self._folders_done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    def _folders_done(self, plan) -> None:
        self.folder_plan = plan
        self.tree.clear()
        root = Path(plan.root)
        for m in plan.merges:
            top = QTreeWidgetItem([f"merge ({m.confidence:.2f})", m.recommended])
            top.setToolTip(0, m.reason)
            for f in m.folders:
                top.addChild(QTreeWidgetItem([str(Path(f).relative_to(root)), ""]))
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        if plan.empty_folders:
            empty = QTreeWidgetItem(["empty folders", "(removed)"])
            for d in plan.empty_folders:
                empty.addChild(QTreeWidgetItem([str(Path(d).relative_to(root)), ""]))
            self.tree.addTopLevelItem(empty)
        self.btn_merge.setEnabled(bool(plan.merges or plan.empty_folders))
        if not plan.merges:
            self.tree.addTopLevelItem(QTreeWidgetItem(["No similar folders found", ""]))

    def _apply_merge(self) -> None:
        if not self.folder_plan:
            return
        move_plan = fp.to_move_plan(self.folder_plan, Path(self.folder_plan.root))
        moves = [i for i in move_plan.items if i.document_type != "rmdir"]
        if QMessageBox.question(
                self, "Apply folder merge",
                f"Move {len(moves)} file(s) into the merged folders?\n\n"
                f"Emptied folders are removed. The whole merge is undoable.") != QMessageBox.Yes:
            return
        self.btn_merge.setEnabled(False)
        self.worker = workers.ApplyWorker(move_plan)
        self.worker.done.connect(self._apply_done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    # --------------------------------------------------------------- settings
    def _settings(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel(f"<h3>Settings</h3><p>Saved to <code>{ENV_PATH}</code></p>"))

        box = QGroupBox("Model backend")
        f = QFormLayout(box)
        self.set_backend = QComboBox()
        self.set_backend.addItems(["none", "local", "url"])
        self.set_backend.setCurrentText(self.settings.llm.backend)
        self.set_backend.setToolTip(
            "none = offline heuristic\n"
            "local = Ollama protocol (/api/chat) - the URL may point at another machine\n"
            "url = OpenAI-compatible protocol (/v1/chat/completions)")
        self.set_local_url = QLineEdit(self.settings.llm.local_base_url)
        self.set_local_url.setToolTip("Any Ollama server, e.g. http://localhost:11434 "
                                      "or http://10.0.0.5:11434")
        self.set_local_model = QComboBox()
        self.set_local_model.setEditable(True)
        self.set_local_model.setCurrentText(self.settings.llm.local_model)
        self.set_local_model.setToolTip("Press 'List models' to load what the server has.")
        self.set_url_url = QLineEdit(self.settings.llm.url_base_url)
        self.set_url_model = QLineEdit(self.settings.llm.url_model)
        self.set_url_key = QLineEdit(self.settings.llm.url_api_key)
        self.set_url_key.setEchoMode(QLineEdit.Password)
        self.set_url_key.setToolTip("A raw key, or env:VARNAME to read it from the "
                                    "environment instead of storing it.")
        model_row = QHBoxLayout()
        model_row.addWidget(self.set_local_model, 1)
        b_list = QPushButton("List models")
        b_list.clicked.connect(self._list_models)
        model_row.addWidget(b_list)

        f.addRow("Backend", self.set_backend)
        f.addRow("Ollama base URL", self.set_local_url)
        f.addRow("Ollama model", model_row)
        f.addRow("URL base URL", self.set_url_url)
        f.addRow("URL model", self.set_url_model)
        f.addRow("URL API key", self.set_url_key)
        lay.addWidget(box)

        gbox = QGroupBox("GPU (local backend only)")
        gf = QFormLayout(gbox)
        self.set_gpu = QComboBox()
        self.set_gpu.addItems(["-1 (offload to GPU)", "0 (force CPU)"])
        self.set_gpu.setCurrentIndex(0 if self.settings.llm.num_gpu != 0 else 1)
        self.gpu_info = QLabel()
        self.gpu_info.setWordWrap(True)
        gf.addRow("Layer offload", self.set_gpu)
        gf.addRow("Detected", self.gpu_info)
        lay.addWidget(gbox)

        tbox = QGroupBox("Thresholds and naming")
        tf = QFormLayout(tbox)
        self.set_auto = QDoubleSpinBox()
        self.set_auto.setRange(0.0, 1.0)
        self.set_auto.setSingleStep(0.01)
        self.set_auto.setValue(self.settings.auto_ready)
        self.set_auto.setToolTip("At or above this confidence a suggestion is ticked "
                                 "automatically.")
        self.set_review = QDoubleSpinBox()
        self.set_review.setRange(0.0, 1.0)
        self.set_review.setSingleStep(0.01)
        self.set_review.setValue(self.settings.needs_review)
        self.set_style = QComboBox()
        self.set_style.addItems(["title", "sentence", "date_first", "context_first"])
        self.set_style.setCurrentText(self.settings.naming_style)
        tf.addRow("Auto-ready at", self.set_auto)
        tf.addRow("Needs review at", self.set_review)
        tf.addRow("Naming style", self.set_style)
        lay.addWidget(tbox)

        row = QHBoxLayout()
        b_test = QPushButton("Test connection")
        b_test.clicked.connect(self._test_llm)
        b_save = QPushButton("Save")
        b_save.clicked.connect(self._save_settings)
        b_rules = QPushButton("Rules and memory...")
        b_rules.clicked.connect(self._open_rules)
        b_back = QPushButton("Back")
        b_back.clicked.connect(lambda: self.stack.setCurrentIndex(HOME))
        row.addWidget(b_test)
        row.addWidget(b_save)
        row.addWidget(b_rules)
        row.addWidget(b_back)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        self._refresh_gpu_label()
        return w

    # ---------------------------------------------------- rules + entity memory
    def _rules(self) -> QWidget:
        """User rules and project/client memory. PRD 10.23, 10.24."""
        from ..rules.engine import CONDITION_TYPES

        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel(
            "<h3>Rules and memory</h3>"
            "<p>A user rule beats everything else, including the model's confidence.<br>"
            "Priority: <b>user rule &rarr; safety rule &rarr; project/client memory "
            "&rarr; learned correction &rarr; AI &rarr; default taxonomy</b>.</p>"))

        rbox = QGroupBox("User rules")
        rl = QVBoxLayout(rbox)
        self.rules_table = QTableWidget(0, 4)
        self.rules_table.setHorizontalHeaderLabels(["Name", "When", "Value", "Send to"])
        self.rules_table.horizontalHeader().setStretchLastSection(True)
        self.rules_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.rules_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        rl.addWidget(self.rules_table)

        form = QHBoxLayout()
        self.rule_name = QLineEdit()
        self.rule_name.setPlaceholderText("Rule name")
        self.rule_cond = QComboBox()
        self.rule_cond.addItems(list(CONDITION_TYPES))
        self.rule_cond.setToolTip(
            "filename_contains / content_contains / extension_is / folder_is\n"
            "never_move: files in that folder are pinned in place")
        self.rule_value = QLineEdit()
        self.rule_value.setPlaceholderText("Value, e.g. cv")
        self.rule_dest = QLineEdit()
        self.rule_dest.setPlaceholderText("Personal/Career")
        for widget in (self.rule_name, self.rule_cond, self.rule_value, self.rule_dest):
            form.addWidget(widget, 1)
        rl.addLayout(form)

        rbtns = QHBoxLayout()
        b_add = QPushButton("Add rule")
        b_add.clicked.connect(self._add_rule)
        b_del = QPushButton("Delete selected")
        b_del.clicked.connect(self._delete_rule)
        rbtns.addWidget(b_add)
        rbtns.addWidget(b_del)
        rbtns.addStretch(1)
        rl.addLayout(rbtns)
        lay.addWidget(rbox)

        ebox = QGroupBox("Project and client memory")
        el = QVBoxLayout(ebox)
        el.addWidget(QLabel("A preferred folder only routes files when it is the "
                            "entity's own folder, e.g. Work/Projects/Scanvas."))
        self.ent_table = QTableWidget(0, 4)
        self.ent_table.setHorizontalHeaderLabels(["Type", "Name", "Preferred folder", "Seen"])
        self.ent_table.horizontalHeader().setStretchLastSection(True)
        self.ent_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        el.addWidget(self.ent_table)
        eform = QHBoxLayout()
        self.ent_type = QComboBox()
        self.ent_type.addItems(["project", "client"])
        self.ent_name = QLineEdit()
        self.ent_name.setPlaceholderText("Scanvas")
        self.ent_folder = QLineEdit()
        self.ent_folder.setPlaceholderText("Work/Projects/Scanvas")
        b_ent = QPushButton("Remember")
        b_ent.clicked.connect(self._add_entity)
        for widget in (self.ent_type, self.ent_name, self.ent_folder):
            eform.addWidget(widget, 1)
        eform.addWidget(b_ent)
        el.addLayout(eform)
        lay.addWidget(ebox)

        back = QPushButton("Back")
        back.clicked.connect(lambda: self.stack.setCurrentIndex(SETTINGS))
        lay.addWidget(back)
        return w

    def _refresh_rules(self) -> None:
        rows = repo.list_rules(enabled_only=False)
        self.rules_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            values = (row["rule_name"] or "-", row["condition_type"],
                      row["condition_value"] or "", row["destination"] or "(pin in place)")
            for c, v in enumerate(values):
                item = QTableWidgetItem(str(v))
                if c == 0:
                    item.setData(Qt.UserRole, row["id"])
                self.rules_table.setItem(r, c, item)

        ents = repo.list_entities()
        self.ent_table.setRowCount(len(ents))
        for r, e in enumerate(ents):
            for c, v in enumerate((e["entity_type"], e["canonical_name"],
                                   e["preferred_folder"] or "(no routing)", e["hits"])):
                self.ent_table.setItem(r, c, QTableWidgetItem(str(v)))

    def _add_rule(self) -> None:
        cond = self.rule_cond.currentText()
        value = self.rule_value.text().strip()
        dest = self.rule_dest.text().strip()
        if cond != "never_move" and not dest:
            QMessageBox.information(self, "Destination needed",
                                    "Give a destination, or choose never_move.")
            return
        if not value:
            QMessageBox.information(self, "Value needed", "Give a value to match on.")
            return
        repo.add_rule(self.rule_name.text().strip() or cond, cond, value, dest)
        self.rule_name.clear()
        self.rule_value.clear()
        self.rule_dest.clear()
        self._refresh_rules()

    def _delete_rule(self) -> None:
        rows = self.rules_table.selectionModel().selectedRows()
        if not rows:
            return
        rid = self.rules_table.item(rows[0].row(), 0).data(Qt.UserRole)
        if rid:
            repo.delete_rule(rid)
            self._refresh_rules()

    def _add_entity(self) -> None:
        name = self.ent_name.text().strip()
        folder = self.ent_folder.text().strip()
        if not (name and folder):
            QMessageBox.information(self, "Missing", "Both a name and a folder are needed.")
            return
        repo.upsert_entity(self.ent_type.currentText(), name, folder)
        self.ent_name.clear()
        self.ent_folder.clear()
        self._refresh_rules()

    def _open_rules(self) -> None:
        self._refresh_rules()
        self.stack.setCurrentIndex(RULES)

    def _list_models(self) -> None:
        """Ask the Ollama server which models it has. Works for a remote host too."""
        base = self.set_local_url.text().strip().rstrip("/")
        try:
            import json
            import urllib.request
            with urllib.request.urlopen(base + "/api/tags", timeout=10) as r:
                names = [m["name"] for m in json.loads(r.read()).get("models", [])]
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "Cannot reach server",
                                f"{base} did not answer:\n{e}")
            return
        if not names:
            QMessageBox.information(self, "No models",
                                    f"{base} is up but has no models pulled.")
            return
        keep = self.set_local_model.currentText()
        self.set_local_model.clear()
        self.set_local_model.addItems(names)
        self.set_local_model.setCurrentText(keep if keep in names else names[0])
        self.statusBar().showMessage(f"{base}: {len(names)} model(s) available")

    def _refresh_gpu_label(self) -> None:
        info = gpu.detect()
        if info.available:
            txt = ", ".join(f"{d['name']} ({d['memory_mb']} MB)" for d in info.devices)
        else:
            txt = "No NVIDIA GPU found - the model will run on the CPU."
        loaded = gpu.ollama_runtime(self.settings.llm.local_base_url) \
            if self.settings.llm.backend == "local" else []
        for m in loaded:
            txt += f"<br>{m['name']}: {m['gpu_percent']}% on GPU"
        self.gpu_info.setText(txt)

    def _save_settings(self) -> None:
        updates = {
            "ORGANIZER_LLM_BACKEND": self.set_backend.currentText(),
            "ORGANIZER_LOCAL_BASE_URL": self.set_local_url.text().strip(),
            "ORGANIZER_LOCAL_MODEL": self.set_local_model.currentText().strip(),
            "ORGANIZER_URL_BASE_URL": self.set_url_url.text().strip(),
            "ORGANIZER_URL_MODEL": self.set_url_model.text().strip(),
            "ORGANIZER_URL_API_KEY": self.set_url_key.text().strip(),
            "ORGANIZER_NUM_GPU": "-1" if self.set_gpu.currentIndex() == 0 else "0",
            "ORGANIZER_AUTO_READY": f"{self.set_auto.value():.2f}",
            "ORGANIZER_NEEDS_REVIEW": f"{self.set_review.value():.2f}",
            "ORGANIZER_NAMING_STYLE": self.set_style.currentText(),
        }
        path = set_env_values(updates)
        # re-read so the running session picks the change up immediately
        import os
        for k, v in updates.items():
            os.environ[k] = v
        self.settings = Settings.load()
        self._refresh_status()
        self._refresh_gpu_label()
        QMessageBox.information(self, "Saved", f"Settings written to {path}")

    def _test_llm(self) -> None:
        self._save_settings_quiet()
        c = LLMClient(self.settings.llm)
        if not c.available():
            QMessageBox.information(self, "Backend is 'none'",
                                    "The offline heuristic classifier will be used.")
            return
        ok, msg = c.ping()
        if ok:
            extra = ""
            for m in gpu.ollama_runtime(self.settings.llm.local_base_url):
                extra += f"\n{m['name']}: {m['gpu_percent']}% on GPU"
            QMessageBox.information(self, "Connected", f"Model replied: {msg}{extra}")
        else:
            QMessageBox.warning(self, "Connection failed", msg)

    def _save_settings_quiet(self) -> None:
        import os
        os.environ["ORGANIZER_LLM_BACKEND"] = self.set_backend.currentText()
        os.environ["ORGANIZER_LOCAL_BASE_URL"] = self.set_local_url.text().strip()
        os.environ["ORGANIZER_LOCAL_MODEL"] = self.set_local_model.currentText().strip()
        os.environ["ORGANIZER_URL_BASE_URL"] = self.set_url_url.text().strip()
        os.environ["ORGANIZER_URL_MODEL"] = self.set_url_model.text().strip()
        os.environ["ORGANIZER_URL_API_KEY"] = self.set_url_key.text().strip()
        self.settings = Settings.load()

    # ------------------------------------------------------------------ misc
    def _fail(self, msg: str) -> None:
        self.btn_scan.setEnabled(True)
        self.btn_apply.setEnabled(True)
        self.btn_merge.setEnabled(True)
        QMessageBox.warning(self, "Problem", msg)
        if self.stack.currentIndex() == PROGRESS:
            self.stack.setCurrentIndex(INVENTORY)
