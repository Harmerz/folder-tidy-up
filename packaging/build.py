"""One-command build: PyInstaller bundle, then the Inno Setup installer if available.

    .venv\\Scripts\\python.exe packaging/build.py            # bundle only
    .venv\\Scripts\\python.exe packaging/build.py --installer # bundle + Setup.exe

Inno Setup is optional; if `iscc` is not on PATH the bundle is still produced and the
script says where to get the compiler. PRD 31.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "packaging" / "organizer.spec"
DIST = ROOT / "dist" / "LocalAIFileOrganizer"


def run(cmd: list[str], **kw) -> int:
    print(">", " ".join(str(c) for c in cmd))
    return subprocess.run(cmd, cwd=ROOT, check=False, **kw).returncode


def build_bundle() -> bool:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("PyInstaller is missing. Install it:\n"
              "  .venv\\Scripts\\python.exe -m pip install pyinstaller")
        return False
    code = run([sys.executable, "-m", "PyInstaller", str(SPEC), "--noconfirm",
                "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build")])
    if code != 0:
        print("PyInstaller failed.")
        return False
    exe = DIST / "LocalAIFileOrganizer.exe"
    if not exe.exists():
        print(f"Build reported success but {exe} is missing.")
        return False
    size = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"\nBundle ready: {DIST}  ({size / 1e6:.0f} MB)")
    return True


def smoke_test() -> bool:
    """The bundle is only useful if the frozen app actually starts."""
    exe = DIST / "LocalAIFileOrganizer.exe"
    out = subprocess.run([str(exe), "ocr"], capture_output=True, text=True, timeout=180)
    ok = out.returncode == 0 and "OCR engines" in out.stdout
    print(("smoke test: OK - " + out.stdout.strip().splitlines()[0]) if ok
          else f"smoke test FAILED:\n{out.stdout}\n{out.stderr}")
    return ok


def build_installer() -> bool:
    iscc = shutil.which("iscc") or shutil.which("ISCC")
    if not iscc:
        print("\nInno Setup (iscc) is not on PATH - skipping the installer.\n"
              "  Get it from https://jrsoftware.org/isdl.php, then re-run with --installer.")
        return False
    code = run([iscc, str(ROOT / "packaging" / "installer.iss")])
    if code != 0:
        print("Inno Setup failed.")
        return False
    out = ROOT / "packaging" / "Output" / "LocalAIFileOrganizer-Setup.exe"
    print(f"\nInstaller ready: {out}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the packaged app")
    ap.add_argument("--installer", action="store_true",
                    help="also compile the Inno Setup installer")
    ap.add_argument("--skip-test", action="store_true")
    args = ap.parse_args()

    if not build_bundle():
        return 1
    if not args.skip_test and not smoke_test():
        return 1
    if args.installer and not build_installer():
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
