"""Local vision model wrapper. PRD 10.6, 13.3.

Output is CONTEXT for the classifier only - it never decides file operations.
Used selectively: only when OCR + metadata leave the image type uncertain.
"""
from __future__ import annotations

from pathlib import Path

from ..llm import parser
from ..llm.client import LLMClient, LLMUnavailable

SYSTEM = "You describe images for a file organizer. Be concise. Return JSON only."

PROMPT = (
    "Describe this image for filing. Return ONLY JSON with keys:\n"
    '{"image_type":"photo|screenshot|scanned document|receipt|invoice|poster|'
    'design asset|diagram|chart|meme|unknown image",'
    '"description":"one short sentence",'
    '"visible_entities":["..."],'
    '"confidence":0.0-1.0}'
)


def describe(image_path: Path, client: LLMClient) -> dict:
    """Return {image_type, description, visible_entities, confidence} or {} on failure."""
    try:
        reply = client.vision(SYSTEM, PROMPT, image_path)
    except LLMUnavailable:
        return {}
    data = parser.parse_json(reply)
    if not isinstance(data, dict):
        return {"description": reply.strip()[:300]} if reply else {}
    return data
