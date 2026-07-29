"""Image metadata + screenshot/photo heuristic. PRD 10.5. Pillow optional; OCR optional."""
from __future__ import annotations

from pathlib import Path


def _dimensions(path: Path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size, dict(im.info)
    except Exception:
        return None, {}


def _exif(path: Path) -> dict:
    """Return {'camera': bool, 'capture_date': 'YYYY-MM-DD'|''}. PRD 10.5, 10.8."""
    try:
        from PIL import Image, ExifTags
        with Image.open(path) as im:
            exif = im.getexif()
            if not exif:
                return {"camera": False, "capture_date": ""}
            tags = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
            # DateTimeOriginal may live in the Exif IFD
            try:
                ifd = exif.get_ifd(ExifTags.IFD.Exif)
                for k, v in ifd.items():
                    tags.setdefault(ExifTags.TAGS.get(k, k), v)
            except Exception:
                pass
            camera = any(k in tags for k in ("Make", "Model", "FocalLength", "DateTimeOriginal"))
            raw = str(tags.get("DateTimeOriginal") or tags.get("DateTime") or "")
            date = ""
            if raw and ":" in raw:               # "2026:07:21 14:20:12"
                d = raw.split(" ")[0].replace(":", "-")
                if len(d) == 10:
                    date = d
            return {"camera": camera, "capture_date": date}
    except Exception:
        return {"camera": False, "capture_date": ""}


# common screen resolutions -> screenshot signal
_SCREEN_SIZES = {(1920, 1080), (2560, 1440), (1366, 768), (1440, 900),
                 (1280, 720), (3840, 2160), (1170, 2532), (1080, 1920)}


def extract(path: Path, use_ocr: bool = False) -> dict:
    size, _info = _dimensions(path)
    name = path.name.lower()
    ex = _exif(path)
    camera = ex["camera"]
    capture_date = ex["capture_date"]

    signals = []
    if name.startswith("screenshot") or "screen shot" in name:
        signals.append("name")
    if size in _SCREEN_SIZES:
        signals.append("screen_resolution")
    if not camera:
        signals.append("no_camera_exif")

    if camera:
        image_type = "photo"
    elif len(signals) >= 2:
        image_type = "screenshot"
    else:
        image_type = "unknown image"

    ocr_text, ocr_engine = "", ""
    if use_ocr and image_type != "photo":
        ocr_text, ocr_engine = _ocr(path)
        # lots of text on a no-camera image is itself a screenshot signal (PRD 10.5)
        if ocr_text and image_type == "unknown image" and not camera:
            image_type = "screenshot"

    parts = [f"image_type={image_type}"]
    if size:
        parts.append(f"dimensions={size[0]}x{size[1]}")
    parts.append("camera_exif=" + ("yes" if camera else "no"))
    if ocr_text:
        parts.append("ocr:\n" + ocr_text[:2000])
    if capture_date:
        parts.append(f"capture_date={capture_date}")
    return {"text": "\n".join(parts), "title": "", "status": "ok",
            "image_type": image_type, "ocr_text": ocr_text, "ocr_engine": ocr_engine,
            "capture_date": capture_date,
            "width": size[0] if size else None, "height": size[1] if size else None}


def _ocr(path: Path) -> tuple[str, str]:
    """Delegate to the multi-engine OCR module. Returns (text, engine_used)."""
    from . import ocr as ocr_mod
    return ocr_mod.run(path)
