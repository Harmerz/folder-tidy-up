# PyInstaller spec for Local AI File Organizer. PRD 31 (packaging).
#
# Build:  .venv\Scripts\python.exe -m PyInstaller packaging/organizer.spec --noconfirm
# Output: dist/LocalAIFileOrganizer/LocalAIFileOrganizer.exe
#
# One-folder (not one-file) on purpose: PySide6 one-file builds unpack ~200 MB to a temp
# directory on every launch, which is slow and trips antivirus. A folder build starts fast
# and is what the Inno Setup script installs.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

block_cipher = None
ROOT = Path(SPECPATH).parent          # noqa: F821 - SPECPATH is injected by PyInstaller

# Windows OCR lives in split winrt-* packages that PyInstaller cannot see statically.
hidden = [
    # Windows OCR lives in split winrt-* packages PyInstaller cannot see statically
    "winrt.windows.media.ocr", "winrt.windows.graphics.imaging",
    "winrt.windows.storage", "winrt.windows.storage.streams",
    "winrt.windows.globalization", "winrt.windows.foundation",
    "winrt.windows.foundation.collections",
    # the GUI is imported lazily inside `organizer gui`, so pull it in explicitly
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
    "app.ui.app", "app.ui.main_window", "app.ui.workers", "app.ui.recent",
    # optional extractors, also imported lazily
    "fitz", "docx", "PIL.Image", "PIL.ExifTags", "charset_normalizer",
]
try:
    hidden += collect_submodules("winrt")
except Exception:                      # winrt not installed - Windows OCR simply absent
    pass

a = Analysis(                          # noqa: F821
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / ".env.example"), ".")],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    # keep the bundle lean - these are optional or dev-only
    excludes=["tkinter", "pytest", "PySide6.QtWebEngineCore", "PySide6.Qt3DCore",
              "PySide6.QtQuick3D", "PySide6.QtCharts", "PySide6.QtDataVisualization",
              "matplotlib", "numpy.distutils"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)   # noqa: F821

exe = EXE(                             # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="LocalAIFileOrganizer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,      # the CLI is a first-class interface; `gui` opens the window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(                        # noqa: F821
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="LocalAIFileOrganizer",
)
