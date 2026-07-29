"""Project / client memory. PRD 10.24, 16.6.

The LLM proposes a project/client name; this module remembers it and its preferred
folder so later runs stay consistent (an "existing project rule" in the PRD 10.23
priority chain, above the raw AI recommendation).
"""
from __future__ import annotations

import json
from typing import Optional

from ..database import repository as repo


def _norm(s: str) -> str:
    return (s or "").strip().lower()


def load_map() -> dict[str, dict]:
    """name/alias (lowercased) -> entity row."""
    out: dict[str, dict] = {}
    for row in repo.list_entities():
        out[_norm(row["canonical_name"])] = row
        try:
            for a in json.loads(row["aliases"] or "[]"):
                out[_norm(a)] = row
        except (json.JSONDecodeError, TypeError):
            pass
    return out


def preferred_folder(name: str, emap: dict[str, dict]) -> Optional[str]:
    row = emap.get(_norm(name))
    if row and row["preferred_folder"]:
        return row["preferred_folder"]
    return None


def is_entity_folder(name: str, folder: str) -> bool:
    """True when `folder` is that entity's own folder, e.g. Work/Projects/Scanvas.

    Only such a folder may become an entity's preferred_folder (PRD 10.24). Remembering
    a document-type folder instead (Work/Contracts, because the first sighting happened
    to be a contract) would drag every later file for that entity into it - an invoice
    would land in Work/Contracts.
    """
    if not name or not folder:
        return False
    leaf = folder.replace("\\", "/").rstrip("/").split("/")[-1]
    return leaf.strip().lower() == name.strip().lower()


def remember(entity_type: str, name: str, folder: str) -> None:
    """Record a sighting. The preferred folder is only stored when it belongs to the
    entity itself; otherwise the name is remembered with no routing power."""
    if not name:
        return
    pref = folder if is_entity_folder(name, folder) else ""
    repo.upsert_entity(entity_type, name.strip(), pref)


def known_names(emap: dict[str, dict], entity_type: str) -> list[str]:
    seen, out = set(), []
    for row in emap.values():
        if row["entity_type"] == entity_type and row["id"] not in seen:
            seen.add(row["id"])
            out.append(row["canonical_name"])
    return sorted(out)
