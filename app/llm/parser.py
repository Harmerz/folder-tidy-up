"""Extract JSON from a model reply, with light repair. PRD 13.5."""
from __future__ import annotations

import json
import re
from typing import Optional

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)
# reasoning models (qwen3, deepseek-r1) prefix their answer with a thinking block
_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def parse_json(text: str) -> Optional[dict]:
    if not text:
        return None
    text = _THINK.sub("", text).strip()

    # strip code fences
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()

    # direct
    obj = _try(text)
    if obj is not None:
        return obj

    # grab first balanced {...}
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                obj = _try(text[start:i + 1])
                if obj is not None:
                    return obj
    # last resort: trailing-comma cleanup
    candidate = re.sub(r",\s*([}\]])", r"\1", text[start:])
    return _try(candidate)


def _try(s: str) -> Optional[dict]:
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except (json.JSONDecodeError, ValueError):
        return None
