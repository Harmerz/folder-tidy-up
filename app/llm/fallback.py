"""Heuristic classifier when no LLM is available or JSON fails. PRD 13.5 step 3.

Keyword + filename rules. Confidence deliberately capped low so results land in
'needs review' or 'leave unchanged' rather than auto-applying.
"""
from __future__ import annotations

import re

from .schemas import AnalyzerInput

# keyword -> (category, subcategory, document_type)
_KEYWORDS = [
    (r"\binvoice\b|\bfaktur\b|\btagihan\b", ("Finance", "Invoices", "invoice")),
    (r"\breceipt\b|\bkwitansi\b|\bstruk\b", ("Finance", "Receipts", "receipt")),
    (r"\bbank statement\b|\brekening\b", ("Finance", "Bank Statements", "report")),
    (r"\btax\b|\bpajak\b|\bnpwp\b", ("Finance", "Taxes", "form")),
    (r"\bcontract\b|\bagreement\b|\bkontrak\b|\bperjanjian\b", ("Work", "Contracts", "contract")),
    (r"\bproposal\b|\bpenawaran\b", ("Work", "Proposals", "proposal")),
    (r"\breport\b|\blaporan\b", ("Work", "Reports", "report")),
    (r"\bresume\b|\bcv\b|curriculum vitae", ("Personal", "Career", "resume")),
    (r"\bcertificate\b|\bsertifikat\b|\bcertificat", ("Academic", "Certificates", "certificate")),
    (r"\bassignment\b|\btugas\b", ("Academic", "Assignments", "assignment")),
    (r"\bpaper\b|\bjournal\b|\bthesis\b|\bskripsi\b", ("Academic", "Research", "paper")),
    (r"\bktp\b|\bpassport\b|\bpaspor\b|identity", ("Personal", "Identity", "identity document")),
]

_NOISE = re.compile(r"[-_]+")


def classify(inp: AnalyzerInput) -> dict:
    hay = f"{inp.filename} {inp.extracted_text} {inp.ocr_text} {inp.document_type_hint}".lower()

    # images: use the metadata hint
    itype = inp.metadata.get("image_type") if isinstance(inp.metadata, dict) else None
    if itype == "screenshot" or "screenshot" in inp.filename.lower():
        title = _title_from(inp) or "Screenshot"
        return {"title": title, "category": "Media", "subcategory": "Screenshots",
                "document_type": "screenshot",
                "destination": "Media/Screenshots",
                "confidence": 0.55 if inp.ocr_text else 0.4,
                "reason": "Detected as screenshot from filename/metadata."}
    if itype == "photo":
        return {"title": _title_from(inp) or "Photo", "category": "Media",
                "subcategory": "Photos", "document_type": "photo",
                "destination": "Media/Photos", "confidence": 0.5,
                "reason": "Camera EXIF present - treated as photo."}

    for pattern, (cat, sub, dtype) in _KEYWORDS:
        if re.search(pattern, hay):
            return {"title": _title_from(inp) or f"{sub} {dtype}".title(),
                    "category": cat, "subcategory": sub, "document_type": dtype,
                    "destination": f"{cat}/{sub}", "confidence": 0.6,
                    "reason": f"Keyword match for {dtype}."}

    if inp.extension in (".zip", ".rar", ".7z"):
        return {"title": _title_from(inp) or inp.filename, "category": "Archives",
                "document_type": "archive", "destination": "Archives",
                "confidence": 0.5, "reason": "Archive file."}

    return {"title": _title_from(inp) or "Untitled", "category": "Uncategorized",
            "document_type": "unknown", "destination": "Uncategorized",
            "confidence": 0.3, "reason": "No confident signal; left for review."}


def _title_from(inp: AnalyzerInput) -> str:
    base = _NOISE.sub(" ", inp.filename.rsplit(".", 1)[0]).strip()
    words = [w for w in base.split() if w]
    return " ".join(words[:5]).title() if words else ""
