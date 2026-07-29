"""Analyze one file: LLM (if available) with heuristic fallback. PRD 10.7, 10.9, 13.5."""
from __future__ import annotations

from ..llm import fallback, parser, prompts
from ..llm.client import LLMClient, LLMUnavailable
from ..llm.schemas import AnalyzerInput, AnalyzerOutput


def analyze(inp: AnalyzerInput, client: LLMClient | None) -> tuple[AnalyzerOutput, str]:
    """Return (output, engine) where engine is 'llm' | 'heuristic'."""
    if client is not None and client.available():
        try:
            reply = client.chat(prompts.SYSTEM, prompts.classification_prompt(inp))
            data = parser.parse_json(reply)
            if data is None:
                # one repair retry (PRD 13.5)
                reply = client.chat(
                    prompts.SYSTEM,
                    prompts.classification_prompt(inp)
                    + "\n\nYour previous reply was not valid JSON. Return ONLY the JSON object.",
                )
                data = parser.parse_json(reply)
            if data is not None:
                return AnalyzerOutput.coerce(data), "llm"
        except LLMUnavailable:
            pass  # fall through to heuristic

    data = fallback.classify(inp)
    return AnalyzerOutput.coerce(data), "heuristic"
