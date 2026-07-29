"""Frozen-build entry point.

`app/main.py` uses package-relative imports, so PyInstaller cannot use it as the script
directly - it would run as a top-level module with no parent package. This wrapper imports
the package properly and calls into it.
"""
from app.main import main

if __name__ == "__main__":
    main()
