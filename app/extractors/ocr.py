"""OCR engines, offline only. PRD 10.4, 13.4.

Engine order (first one that works wins):
  1. windows  - Windows.Media.Ocr, built into Windows 10/11, no extra binary (needs `winsdk`)
  2. tesseract- pytesseract + the Tesseract binary
  3. paddle   - PaddleOCR (heavy; only if the user installed it)
Every engine is optional. With none installed, `run()` returns "" and the pipeline
degrades to metadata-only image classification instead of failing.

Preprocessing (PRD 10.4) is applied when Pillow is available: grayscale + upscale small
images, which is what actually moves the needle for screenshots.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

ENGINES = ("windows", "tesseract", "paddle")
_MIN_SIDE = 1000          # upscale below this - OCR accuracy drops on small screenshots


def available_engines() -> list[str]:
    out = []
    if _windows_ready():
        out.append("windows")
    if _tesseract_ready():
        out.append("tesseract")
    if _paddle_ready():
        out.append("paddle")
    return out


# ---------- availability probes ----------
def _winrt_modules():
    """Return the Windows OCR modules, or None. Supports both distributions:
    the split `winrt-Windows.*` wheels (current) and the older `winsdk` bundle."""
    try:
        import winrt.windows.graphics.imaging as imaging
        import winrt.windows.media.ocr as ocr
        import winrt.windows.storage as storage
        return imaging, ocr, storage
    except ImportError:
        pass
    try:
        import winsdk.windows.graphics.imaging as imaging
        import winsdk.windows.media.ocr as ocr
        import winsdk.windows.storage as storage
        return imaging, ocr, storage
    except ImportError:
        return None


def _windows_ready() -> bool:
    return _winrt_modules() is not None


def _tesseract_ready() -> bool:
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def _paddle_ready() -> bool:
    try:
        import paddleocr  # noqa: F401
        return True
    except Exception:
        return False


# ---------- preprocessing ----------
def _preprocess(path: Path):
    """Return a PIL image (grayscale, upscaled if small) or None."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        im = Image.open(path)
        im.load()
    except Exception:
        return None
    im = im.convert("L")
    w, h = im.size
    if min(w, h) < _MIN_SIDE:
        scale = min(3.0, _MIN_SIDE / max(1, min(w, h)))
        im = im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    return im


# ---------- engines ----------
def _run_windows(path: Path) -> str:
    """Windows.Media.Ocr - offline, built into Windows. Async WinRT API driven from a
    private event loop so it never touches the caller's loop."""
    mods = _winrt_modules()
    if mods is None:
        return ""
    imaging, ocr, storage = mods

    async def _go() -> str:
        engine = ocr.OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            langs = ocr.OcrEngine.get_available_recognizer_languages()
            if not langs:
                return ""
            engine = ocr.OcrEngine.try_create_from_language(langs[0])
        if engine is None:
            return ""
        file = await storage.StorageFile.get_file_from_path_async(str(path.resolve()))
        stream = await file.open_async(storage.FileAccessMode.READ)
        decoder = await imaging.BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        result = await engine.recognize_async(bitmap)
        return "\n".join(line.text for line in result.lines)

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_go())
    finally:
        loop.close()


def _run_tesseract(path: Path) -> str:
    import pytesseract
    im = _preprocess(path)
    if im is None:
        from PIL import Image
        im = Image.open(path)
    return pytesseract.image_to_string(im)


def _run_paddle(path: Path) -> str:
    from paddleocr import PaddleOCR
    engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    result = engine.ocr(str(path), cls=True) or []
    lines = []
    for page in result:
        for entry in page or []:
            try:
                lines.append(entry[1][0])
            except (IndexError, TypeError):
                continue
    return "\n".join(lines)


_RUNNERS = {"windows": _run_windows, "tesseract": _run_tesseract, "paddle": _run_paddle}


def run(path: Path, engine: str = "auto", max_chars: int = 4000) -> tuple[str, str]:
    """OCR an image. Returns (text, engine_used). ("", "") when no engine works."""
    order = [engine] if engine in _RUNNERS else list(ENGINES)
    for name in order:
        runner = _RUNNERS.get(name)
        if runner is None:
            continue
        try:
            text = (runner(Path(path)) or "").strip()
        except Exception:
            continue                      # engine present but failed - try the next
        if text:
            return text[:max_chars], name
    return "", ""


def quality(text: str) -> float:
    """Rough OCR text-quality score used to gate the vision model (PRD 10.4)."""
    if not text:
        return 0.0
    words = [w for w in text.split() if len(w) > 1]
    if not words:
        return 0.0
    alpha = sum(c.isalnum() or c.isspace() for c in text) / len(text)
    return round(min(1.0, (len(words) / 40) * alpha), 2)
