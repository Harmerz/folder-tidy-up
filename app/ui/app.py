"""GUI entry point. PRD 12, 22."""
from __future__ import annotations

import sys


def run() -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        print("PySide6 is not installed. Install the GUI extra:\n"
              "  .venv\\Scripts\\python.exe -m pip install PySide6", file=sys.stderr)
        return 1

    from .main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Local AI File Organizer")
    # Qt follows the OS light/dark setting on Windows 11 (PRD 22.2)
    win = MainWindow()
    win.show()
    return app.exec()
