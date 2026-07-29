"""Prompt builders. PRD 14."""
from __future__ import annotations

import json

from .schemas import AnalyzerInput

SYSTEM = (
    "You are a file classification assistant for a local file organizer. "
    "You ONLY suggest a name and folder. You never perform file operations."
)

RULES = """Return valid JSON only. No prose, no markdown fences.
Do not invent facts not present in the input.
title: two to five main words, no file extension, descriptive not generic.
Drop noise words (final, new, copy, latest, scan, download) unless meaningful.
Keep meaningful tokens (Invoice, Contract, Signed, invoice numbers, year/month).
category MUST be copied exactly from available_categories - never invent one.
destination MUST start with that category, e.g. "Work/Contracts".
Use "Uncategorized" when content is unclear.
confidence MUST be a bare number between 0.0 and 1.0 (like 0.93) - never a word
like "high" and never a percentage. Be honest: low when the text is sparse."""

SCHEMA = {
    "title": "string",
    "category": "one of the available_categories",
    "subcategory": "string or null",
    "project": "string or null",
    "client": "string or null",
    "document_type": "contract|invoice|receipt|report|proposal|resume|certificate|"
                     "assignment|paper|reference|note|screenshot|photo|archive|unknown",
    "destination": "Category/Subcategory path",
    "confidence": "number 0.0-1.0",
    "reason": "one short sentence",
}


def classification_prompt(inp: AnalyzerInput) -> str:
    from ..config import defaults

    payload = {
        "filename": inp.filename,
        "extension": inp.extension,
        "current_folder": inp.current_folder,
        "metadata": inp.metadata,
        "extracted_text": inp.extracted_text[:8000],
        "ocr_text": inp.ocr_text[:2000],
        "vision_description": inp.vision_description,
        "document_type_hint": inp.document_type_hint,
    }
    # The model picks a destination far better when it can see the whole tree it is
    # allowed to choose from, not just the top-level category names.
    tree_lines = []
    for cat in inp.available_categories:
        subs = defaults.DEFAULT_TAXONOMY.get(cat, [])
        hint = defaults.CATEGORY_HINTS.get(cat, "")
        line = f"  {cat}" + (f"/{{{', '.join(subs)}}}" if subs else "")
        tree_lines.append(line + (f"   <- {hint}" if hint else ""))
    tree = "\n".join(tree_lines)

    return (
        f"{RULES}\n\n"
        f"destination MUST be one of these exact paths (Category or Category/Subcategory):\n"
        f"{tree}\n\n"
        f"Output JSON with exactly these keys:\n{json.dumps(SCHEMA, indent=2)}\n\n"
        f"INPUT:\n{json.dumps(payload, ensure_ascii=False)}\n\n"
        f"JSON:"
    )
