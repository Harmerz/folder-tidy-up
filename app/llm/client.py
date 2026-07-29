"""LLM client with two backends. Stdlib HTTP only (urllib) - no extra deps.

Backends:
  local  -> Ollama-compatible server (POST {base}/api/chat)
  url    -> OpenAI-compatible server (POST {base}/chat/completions, Bearer key)
  none   -> raises Unavailable; caller falls back to heuristics

The two backends are the user's explicit requirement:
  1. local LLM (Ollama)   2. URL LLM API (OpenAI-compatible endpoint)
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path

from ..config.settings import LLMConfig

_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
         ".webp": "image/webp"}


class LLMUnavailable(Exception):
    pass


class LLMClient:
    def __init__(self, cfg: LLMConfig):
        self.cfg = cfg

    # ---- public ----
    def available(self) -> bool:
        return self.cfg.backend in ("local", "url")

    def chat(self, system: str, user: str, json_mode: bool = True) -> str:
        """json_mode constrains the server to emit a JSON object - small local models
        wrap the object in prose otherwise. Turn it off for free-text replies."""
        b = self.cfg.backend
        if b == "local":
            return self._ollama(system, user, json_mode=json_mode)
        if b == "url":
            return self._openai(system, user, json_mode=json_mode)
        raise LLMUnavailable("LLM backend is 'none'")

    def vision(self, system: str, user: str, image_path: Path) -> str:
        """Send an image + prompt to the configured vision model. PRD 10.6, 13.3."""
        b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
        mime = _MIME.get(Path(image_path).suffix.lower(), "image/png")
        b = self.cfg.backend
        if b == "local":
            return self._ollama_vision(system, user, b64)
        if b == "url":
            return self._openai_vision(system, user, b64, mime)
        raise LLMUnavailable("LLM backend is 'none'")

    def ping(self) -> tuple[bool, str]:
        """Cheap reachability check for `organizer llm test`."""
        try:
            out = self.chat("You are a healthcheck.", "Reply with the single word OK.",
                            json_mode=False)
            # reasoning models pad the answer; the point is only that it replied
            first = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
            return True, (first[:80] or "(empty reply)")
        except Exception as e:  # noqa: BLE001
            return False, str(e)

    # ---- backends ----
    def _ollama(self, system: str, user: str, json_mode: bool = True) -> str:
        url = self.cfg.local_base_url.rstrip("/") + "/api/chat"
        body = {
            "model": self.cfg.local_model,
            "stream": False,
            "keep_alive": self.cfg.keep_alive,
            "options": {"temperature": self.cfg.temperature,
                        "num_predict": self.cfg.max_tokens,
                        # GPU offload: -1 = as many layers as VRAM allows, 0 = CPU
                        "num_gpu": self.cfg.num_gpu},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            # Grammar-constrained JSON. Without it small models wrap the object in prose.
            body["format"] = "json"
        # Reasoning models (qwen3, deepseek-r1) otherwise spend the whole num_predict
        # budget inside <think> and return an empty content field.
        body["think"] = False

        try:
            data = self._post(url, body, headers={})
        except LLMUnavailable as e:
            # Older servers / non-reasoning models reject the `think` field.
            if "think" not in str(e).lower():
                raise
            body.pop("think", None)
            data = self._post(url, body, headers={})

        msg = (data.get("message") or {}).get("content")
        if msg is None:
            raise LLMUnavailable(f"unexpected Ollama response: {str(data)[:200]}")
        if not msg.strip():
            thinking = (data.get("message") or {}).get("thinking") or ""
            raise LLMUnavailable(
                "model returned empty content"
                + (" (all tokens went to reasoning - raise ORGANIZER_MAX_TOKENS)"
                   if thinking else ""))
        return msg

    def _openai(self, system: str, user: str, json_mode: bool = True) -> str:
        url = self.cfg.url_base_url.rstrip("/") + "/chat/completions"
        key = self.cfg.resolved_api_key()
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = {
            "model": self.cfg.url_model,
            "temperature": self.cfg.temperature,
            "max_tokens": self.cfg.max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            data = self._post(url, body, headers=headers)
        except LLMUnavailable as e:
            # not every OpenAI-compatible server implements response_format
            if not json_mode or "response_format" not in str(e):
                raise
            body.pop("response_format", None)
            data = self._post(url, body, headers=headers)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMUnavailable(f"unexpected API response: {str(data)[:200]}")

    def _ollama_vision(self, system: str, user: str, b64: str) -> str:
        url = self.cfg.local_base_url.rstrip("/") + "/api/chat"
        body = {
            "model": self.cfg.local_vision_model,
            "stream": False,
            "keep_alive": self.cfg.keep_alive,
            "options": {"temperature": self.cfg.temperature,
                        "num_predict": self.cfg.max_tokens,
                        # GPU offload: -1 = as many layers as VRAM allows, 0 = CPU
                        "num_gpu": self.cfg.num_gpu},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user, "images": [b64]},
            ],
        }
        data = self._post(url, body, headers={})
        msg = (data.get("message") or {}).get("content")
        if msg is None:
            raise LLMUnavailable(f"unexpected Ollama vision response: {str(data)[:200]}")
        return msg

    def _openai_vision(self, system: str, user: str, b64: str, mime: str) -> str:
        url = self.cfg.url_base_url.rstrip("/") + "/chat/completions"
        key = self.cfg.resolved_api_key()
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        body = {
            "model": self.cfg.url_vision_model,
            "temperature": self.cfg.temperature,
            "max_tokens": self.cfg.max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": [
                    {"type": "text", "text": user},
                    {"type": "image_url",
                     "image_url": {"url": f"data:{mime};base64,{b64}"}},
                ]},
            ],
        }
        data = self._post(url, body, headers=headers)
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise LLMUnavailable(f"unexpected vision API response: {str(data)[:200]}")

    # ---- http ----
    def _post(self, url: str, body: dict, headers: dict) -> dict:
        raw = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=raw, method="POST")
        req.add_header("Content-Type", "application/json")
        for k, v in headers.items():
            req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if "CUDA error" in detail or "device kernel image is invalid" in detail:
                raise LLMUnavailable(
                    f"HTTP {e.code} from {url}: the model server could not use the GPU "
                    f"({detail.strip()[:120]}...). This usually means the NVIDIA driver is "
                    f"older than the CUDA kernels the server was built with. Update the "
                    f"driver, or set ORGANIZER_NUM_GPU=0 to run on the CPU.")
            raise LLMUnavailable(f"HTTP {e.code} from {url}: {detail}")
        except urllib.error.URLError as e:
            raise LLMUnavailable(f"cannot reach {url}: {e.reason}")
        except TimeoutError:
            raise LLMUnavailable(f"timeout after {self.cfg.timeout}s: {url}")
