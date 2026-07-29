"""Plan data structures + status assignment. PRD 10.17, 10.16."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional

# status values
AUTO_READY = "auto-ready"
NEEDS_REVIEW = "needs-review"
LEAVE = "leave-unchanged"
FLAGGED = "flagged"


@dataclass
class PlanItem:
    source_path: str
    current_name: str
    suggested_name: str
    current_folder: str
    destination_folder: str        # relative to output root
    dest_path: str                 # absolute, after conflict resolution
    category: str
    subcategory: Optional[str]
    document_type: str
    confidence: float
    reason: str
    engine: str                    # llm | heuristic
    status: str
    selected: bool = False
    note: str = ""
    # what the app first proposed - lets `apply` detect user edits (PRD 10.25)
    original_suggested_name: str = ""
    original_destination: str = ""
    # advisory flags (PRD 10.14, 10.15) - never auto-delete
    duplicate_of: str = ""
    version_group: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Plan:
    root: str
    output_root: str
    mode: str
    items: list[PlanItem] = field(default_factory=list)
    created_at: str = ""
    llm_backend: str = "none"
    llm_model: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        return d

    @staticmethod
    def from_dict(d: dict) -> "Plan":
        items = [PlanItem(**it) for it in d.get("items", [])]
        p = Plan(root=d["root"], output_root=d["output_root"], mode=d.get("mode", ""),
                 items=items, created_at=d.get("created_at", ""),
                 llm_backend=d.get("llm_backend", "none"), llm_model=d.get("llm_model", ""))
        return p


def decide_status(confidence: float, auto_ready: float, needs_review: float,
                  changed: bool) -> str:
    if not changed:
        return LEAVE
    if confidence >= auto_ready:
        return AUTO_READY
    if confidence >= needs_review:
        return NEEDS_REVIEW
    return LEAVE
