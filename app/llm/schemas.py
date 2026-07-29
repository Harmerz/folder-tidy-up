"""Structured analyzer I/O. PRD 33. Plain dataclasses + validation (no hard Pydantic dep)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ..config import defaults


@dataclass
class AnalyzerInput:
    filename: str
    extension: str
    current_folder: str
    metadata: dict = field(default_factory=dict)
    extracted_text: str = ""
    ocr_text: str = ""
    vision_description: str = ""
    document_type_hint: str = ""
    available_categories: list[str] = field(default_factory=lambda: list(defaults.TOP_CATEGORIES))


# Small models often answer "High" / "0.9" / "90%" instead of a bare float.
_WORD_CONFIDENCE = {
    "very high": 0.95, "high": 0.88, "medium": 0.75, "moderate": 0.75,
    "fair": 0.6, "low": 0.4, "very low": 0.2, "unknown": 0.0,
}


def _confidence(value) -> float:
    """Coerce whatever the model said into 0.0-1.0. Unparseable -> 0.0 (leave alone)."""
    if isinstance(value, (int, float)):
        conf = float(value)
    elif isinstance(value, str):
        s = value.strip().lower().rstrip("%")
        if s in _WORD_CONFIDENCE:
            return _WORD_CONFIDENCE[s]
        try:
            conf = float(s)
        except ValueError:
            return 0.0
        if conf > 1.0:                 # "90" or "90%" meant 90 percent
            conf /= 100.0
    else:
        return 0.0
    return max(0.0, min(1.0, conf))


# Safety rule (PRD 10.23 tier 2). Small models often name the document type correctly
# but still pick the wrong branch - qwen3:4b calls a railway invoice `Work/Contracts`.
# For these unambiguous types the document type wins, because misfiling money and
# identity papers is the costliest mistake the app can make. Types that legitimately
# live in several places (contract, report, note, photo) are deliberately absent.
DOC_TYPE_HOME = {
    "invoice": ("Finance", "Invoices"),
    "receipt": ("Finance", "Receipts"),
    "bill": ("Finance", "Bills"),
    "bank statement": ("Finance", "Bank Statements"),
    "tax": ("Finance", "Taxes"),
    "tax document": ("Finance", "Taxes"),
    "resume": ("Personal", "Career"),
    "cv": ("Personal", "Career"),
    "identity document": ("Personal", "Identity"),
    "certificate": ("Academic", "Certificates"),
}


def _valid_sub(category: str, sub: Optional[str]) -> Optional[str]:
    """Keep a subcategory only if the taxonomy actually has it (case-insensitive).
    Work and Media accept free-form leaves (project names, screenshot groups)."""
    if not sub:
        return None
    known = defaults.DEFAULT_TAXONOMY.get(category, [])
    for k in known:
        if k.lower() == sub.lower():
            return k
    return sub if category in ("Work", "Media") else None


def _valid_destination(dest: Optional[str], category: str, sub: Optional[str]) -> str:
    """A model will happily invent 'Work/Resume' or 'Legal'. Anything whose first
    segment is not a real category is rebuilt from the validated category/subcategory,
    so a plan can never point outside the taxonomy. PRD 10.9, 18.15."""
    fallback = "/".join(p for p in (category, sub) if p)
    if not dest:
        return fallback
    parts = [p for p in dest.replace("\\", "/").split("/") if p and p != "."]
    if not parts:
        return fallback
    head = parts[0]
    for cat in defaults.TOP_CATEGORIES:
        if cat.lower() == head.lower():
            if len(parts) == 1:
                return "/".join(p for p in (cat, _valid_sub(cat, sub)) if p)
            leaf = _valid_sub(cat, parts[1])
            if leaf is None:                     # invented subcategory - drop it
                return "/".join(p for p in (cat, _valid_sub(cat, sub)) if p)
            return "/".join([cat, leaf] + parts[2:])
    return fallback


@dataclass
class AnalyzerOutput:
    title: str
    category: str
    subcategory: Optional[str] = None
    project: Optional[str] = None
    client: Optional[str] = None
    document_type: str = "unknown"
    destination: str = "Uncategorized"
    confidence: float = 0.0
    reason: str = ""

    @staticmethod
    def coerce(raw: dict) -> "AnalyzerOutput":
        """Validate + clamp an LLM/heuristic dict into a safe output. PRD 13.5, 18.15."""
        def s(v):
            return v.strip() if isinstance(v, str) and v.strip() else None

        title = (s(raw.get("title")) or "Untitled")[:120]
        cat = s(raw.get("category")) or "Uncategorized"
        if cat not in defaults.TOP_CATEGORIES:
            cat = "Uncategorized"
        sub = _valid_sub(cat, s(raw.get("subcategory")))
        conf = _confidence(raw.get("confidence"))
        doc_type = s(raw.get("document_type")) or "unknown"

        # safety rule: an unambiguous document type overrules a mismatched category
        home = DOC_TYPE_HOME.get(doc_type.lower())
        if home and home[0] != cat:
            cat, sub = home

        dest = _valid_destination(s(raw.get("destination")), cat, sub)
        if home and not dest.startswith(home[0]):
            dest = f"{home[0]}/{home[1]}"
        return AnalyzerOutput(
            title=title, category=cat, subcategory=sub,
            project=s(raw.get("project")), client=s(raw.get("client")),
            document_type=doc_type,
            destination=dest, confidence=conf,
            reason=(s(raw.get("reason")) or "")[:400],
        )
