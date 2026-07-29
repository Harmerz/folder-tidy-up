"""Photo naming + screenshot subfolder routing. PRD 25, 26."""
from __future__ import annotations

import re

from . import naming

# PRD 26 - screenshot content subfolders
SCREENSHOT_SUBFOLDERS = ["Errors", "Payments", "Conversations", "References", "Uncategorized"]

_SCREENSHOT_RULES = [
    ("Errors", r"\berror\b|\bexception\b|\btraceback\b|\bfailed\b|stack ?trace|"
               r"\b40[0-9]\b|\b50[0-9]\b|redirect_uri|null pointer|undefined"),
    ("Payments", r"\bpayment\b|\bpaid\b|\binvoice\b|\breceipt\b|\btransfer\b|"
                 r"\brp ?\d|\$\d|transaction|checkout|bank"),
    ("Conversations", r"\bchat\b|whatsapp|telegram|\bdm\b|message|\bemail\b|inbox|reply"),
    ("References", r"\bdocs?\b|documentation|tutorial|\bapi\b|reference|guide|dashboard"),
]


def should_use_vision(image_type: str, ocr_text: str = "", ocr_ran: bool = False,
                      has_camera_exif: bool = False) -> bool:
    """Vision is expensive, so only call it when cheaper signals left us unsure. PRD 10.6.

    Skip it when the picture is already explained: a camera photo, or a screenshot whose
    OCR came back readable. Use it when the type is unknown, or when OCR ran and produced
    little usable text (a screenshot that is mostly graphics, a poster, a scan).
    """
    from ..extractors.ocr import quality

    if image_type == "photo" or has_camera_exif:
        return False
    if image_type == "unknown image":
        return True
    if image_type == "screenshot":
        # OCR never ran -> we have nothing but filename/size, so look at it
        if not ocr_ran:
            return True
        return quality(ocr_text) < 0.15
    return False


def screenshot_subfolder(text: str, document_type: str = "") -> str:
    """Pick a screenshot subfolder from OCR/description text. PRD 26."""
    hay = f"{text} {document_type}".lower()
    for sub, pattern in _SCREENSHOT_RULES:
        if re.search(pattern, hay):
            return sub
    return "References" if hay.strip() else "Uncategorized"


# Folder names that say nothing about what a photo is of - never use them as an event.
GENERIC_FOLDERS = {
    "downloads", "download", "pictures", "picture", "photos", "photo", "images", "image",
    "dcim", "camera", "camera roll", "screenshots", "desktop", "documents", "new folder",
    "untitled folder", "temp", "tmp", "media", "gallery", "saved pictures", "unduhan",
    "gambar", "foto", "baru", "folder baru",
}


def photo_event(project: str = "", title: str = "", folder_name: str = "") -> str:
    """Best available event name for a photo. PRD 25.

    Order: an entity the model recognised, then the containing folder when it actually
    names something ("RIOT Jogja"), then the model's title. A generic folder like DCIM
    or Downloads is never an event - better to file under the bare month than to invent
    one.
    """
    project = (project or "").strip()
    if project:
        return project

    folder = (folder_name or "").strip()
    if folder and folder.lower() not in GENERIC_FOLDERS and not _looks_like_date(folder):
        return folder

    title = (title or "").strip()
    # a title that is just the old filename ("IMG 8829", "20260721") is not an event
    if title and not _looks_generic_title(title):
        return title
    return ""


def _looks_like_date(text: str) -> bool:
    return bool(re.fullmatch(r"[\d\-_/. ]{4,}", text.strip()))


def _looks_generic_title(title: str) -> bool:
    t = title.strip().lower()
    if _looks_like_date(t):
        return True
    if re.fullmatch(r"(img|dsc|pxl|photo|image|screenshot)[\s_-]*\d*", t):
        return True
    return t in {"photo", "image", "picture", "untitled", "unknown"}


def photo_destination(capture_date: str, event: str = "") -> str:
    """Media/Photos/YEAR/YYYY-MM Event  (PRD 25). Falls back gracefully."""
    if not capture_date:
        return "Media/Photos/Unknown Date"
    year = capture_date[:4]
    ym = capture_date[:7]                       # YYYY-MM
    ev = naming.sanitize_stem(event).strip() if event else ""
    leaf = f"{ym} {ev}".strip() if ev else ym
    return f"Media/Photos/{year}/{leaf}"


def photo_filename(capture_date: str, event: str, extension: str) -> str:
    """`YYYY-MM-DD Event.ext` (PRD 25). Sequence suffix added by conflict resolver."""
    ev = naming.drop_noise(event).strip() if event else ""
    stem = f"{capture_date} {ev}".strip() if ev else (capture_date or "Photo")
    stem = naming.sanitize_stem(naming.apply_style(stem, "title") if ev else stem)
    ext = extension if extension.startswith(".") else f".{extension}"
    return f"{stem}{ext.lower()}"
