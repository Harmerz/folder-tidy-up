"""User settings + LLM backend config, driven by a project `.env` file. PRD 12.7, 13.2, 38.

Config lives in `.env` at the project root (not settings.json). Two LLM backends:
  1. local  - Ollama-style local server (default http://localhost:11434)
  2. url    - any OpenAI-compatible chat completions endpoint (base_url + api_key)

Env vars (see .env.example):
  ORGANIZER_LLM_BACKEND      local | url | none
  ORGANIZER_LOCAL_BASE_URL   ORGANIZER_LOCAL_MODEL
  ORGANIZER_URL_BASE_URL     ORGANIZER_URL_MODEL     ORGANIZER_URL_API_KEY
  ORGANIZER_NAMING_STYLE     ORGANIZER_AUTO_READY    ORGANIZER_NEEDS_REVIEW
  ORGANIZER_INCLUDE_SUBFOLDERS  ORGANIZER_USE_OCR     ORGANIZER_USE_VISION
`ORGANIZER_URL_API_KEY` may be a raw key, or `env:OTHER_VAR` to indirect.
`OPENAI_API_KEY` is used as a fallback when ORGANIZER_URL_API_KEY is unset.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import defaults

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"


def load_dotenv(path: Path = ENV_PATH) -> None:
    """Load KEY=VALUE lines from `.env` into os.environ (does not override real env).
    Uses python-dotenv if installed, else a minimal stdlib parser."""
    try:
        from dotenv import load_dotenv as _ld  # python-dotenv
        _ld(dotenv_path=path, override=False)
        return
    except ImportError:
        pass
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def app_data_dir() -> Path:
    """Local app data dir for the history DB + last plan (PRD 17.5)."""
    base = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), ".local", "share"
    )
    d = Path(base) / "LocalAIFileOrganizer"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _b(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _f(name: str, default: float) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


@dataclass
class LLMConfig:
    backend: str = "none"
    local_base_url: str = "http://localhost:11434"
    local_model: str = "qwen3:4b"
    url_base_url: str = "https://api.openai.com/v1"
    url_model: str = "gpt-4o-mini"
    url_api_key: str = ""
    # vision models (used only when ORGANIZER_USE_VISION=true)
    local_vision_model: str = "qwen2.5vl:3b"
    url_vision_model: str = "gpt-4o-mini"
    temperature: float = 0.1
    timeout: int = 300          # small local models on CPU are slow but do finish
    max_tokens: int = 800       # reasoning models need headroom before the JSON
    # GPU offload for the local backend (Ollama `options.num_gpu`):
    #   -1 = offload as many layers as VRAM allows (default), 0 = force CPU
    num_gpu: int = -1
    # keep the model resident between files so each request skips a reload
    keep_alive: str = "5m"

    @classmethod
    def from_env(cls) -> "LLMConfig":
        return cls(
            backend=os.environ.get("ORGANIZER_LLM_BACKEND", "none").strip() or "none",
            local_base_url=os.environ.get("ORGANIZER_LOCAL_BASE_URL", cls.local_base_url),
            local_model=os.environ.get("ORGANIZER_LOCAL_MODEL", cls.local_model),
            url_base_url=os.environ.get("ORGANIZER_URL_BASE_URL", cls.url_base_url),
            url_model=os.environ.get("ORGANIZER_URL_MODEL", cls.url_model),
            url_api_key=(os.environ.get("ORGANIZER_URL_API_KEY")
                         or os.environ.get("OPENAI_API_KEY", "")),
            local_vision_model=os.environ.get("ORGANIZER_LOCAL_VISION_MODEL",
                                              cls.local_vision_model),
            url_vision_model=os.environ.get("ORGANIZER_URL_VISION_MODEL",
                                            cls.url_vision_model),
            temperature=_f("ORGANIZER_TEMPERATURE", cls.temperature),
            num_gpu=int(_f("ORGANIZER_NUM_GPU", cls.num_gpu)),
            keep_alive=os.environ.get("ORGANIZER_KEEP_ALIVE", cls.keep_alive),
            max_tokens=int(_f("ORGANIZER_MAX_TOKENS", cls.max_tokens)),
            timeout=int(_f("ORGANIZER_TIMEOUT", cls.timeout)),
        )

    def resolved_api_key(self) -> str:
        key = (self.url_api_key or "").strip()
        if key.startswith("env:"):
            return os.environ.get(key[4:], "")
        return key


@dataclass
class Settings:
    llm: LLMConfig = field(default_factory=LLMConfig)
    taxonomy: dict[str, list[str]] = field(
        default_factory=lambda: {k: list(v) for k, v in defaults.DEFAULT_TAXONOMY.items()}
    )
    extra_excludes: list[str] = field(default_factory=list)
    auto_ready: float = defaults.AUTO_READY
    needs_review: float = defaults.NEEDS_REVIEW
    naming_style: str = "title"
    force_language: str = "preserve"
    include_subfolders: bool = False
    use_ocr: bool = False
    use_vision: bool = False

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv()
        excludes = os.environ.get("ORGANIZER_EXTRA_EXCLUDES", "")
        return cls(
            llm=LLMConfig.from_env(),
            extra_excludes=[e.strip() for e in excludes.split(",") if e.strip()],
            auto_ready=_f("ORGANIZER_AUTO_READY", defaults.AUTO_READY),
            needs_review=_f("ORGANIZER_NEEDS_REVIEW", defaults.NEEDS_REVIEW),
            naming_style=os.environ.get("ORGANIZER_NAMING_STYLE", "title"),
            force_language=os.environ.get("ORGANIZER_FORCE_LANGUAGE", "preserve"),
            include_subfolders=_b("ORGANIZER_INCLUDE_SUBFOLDERS", False),
            use_ocr=_b("ORGANIZER_USE_OCR", False),
            use_vision=_b("ORGANIZER_USE_VISION", False),
        )

    def excluded_dirs(self) -> set[str]:
        return defaults.DEFAULT_EXCLUDED_DIRS | set(self.extra_excludes)


# ---- .env writer (used by `organizer config`) ----
def set_env_values(updates: dict[str, str], path: Path = ENV_PATH) -> Path:
    """Update/insert KEY=VALUE pairs in `.env`, preserving existing lines/comments."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                out.append(f"{key}={updates[key]}")
                seen.add(key)
                continue
        out.append(line)
    for key, val in updates.items():
        if key not in seen:
            out.append(f"{key}={val}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path
