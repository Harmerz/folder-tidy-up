"""GPU detection + reporting. PRD 19, 20.3 (High Accuracy Mode uses the GPU).

The organizer itself does no GPU maths - the GPU matters for the model runtime:
  * local backend  -> Ollama offloads transformer layers to the GPU
                      (`options.num_gpu`, set from ORGANIZER_NUM_GPU)
  * OCR            -> PaddleOCR/Torch can run on CUDA when installed
This module reports what is available and whether the loaded model actually landed
on the GPU, so `organizer gpu` can tell the user the truth instead of guessing.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class GPUInfo:
    available: bool = False
    vendor: str = ""
    devices: list[dict] = field(default_factory=list)   # {name, memory_mb, driver}
    torch_cuda: str = ""
    note: str = ""

    @property
    def total_vram_mb(self) -> int:
        return sum(int(d.get("memory_mb") or 0) for d in self.devices)


def _nvidia() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = subprocess.run(
            [exe, "--query-gpu=name,memory.total,driver_version",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    devices = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 3:
            devices.append({"name": parts[0], "memory_mb": parts[1], "driver": parts[2]})
    return devices


def _torch() -> str:
    try:
        import torch
        if torch.cuda.is_available():
            return f"torch {torch.__version__} cuda {torch.version.cuda}"
        return f"torch {torch.__version__} (cpu only)"
    except ImportError:
        return ""


def detect() -> GPUInfo:
    devices = _nvidia()
    info = GPUInfo(available=bool(devices), vendor="NVIDIA" if devices else "",
                   devices=devices, torch_cuda=_torch())
    if not devices:
        info.note = ("No NVIDIA GPU detected via nvidia-smi. Ollama will run on CPU "
                     "(slower but fully functional).")
    return info


def ollama_runtime(base_url: str, timeout: int = 10) -> list[dict]:
    """Ask Ollama which models are loaded and how much sits on the GPU (`/api/ps`).
    Returns [] when the server is unreachable."""
    url = base_url.rstrip("/") + "/api/ps"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
        return []
    out = []
    for m in data.get("models", []):
        total = m.get("size") or 0
        vram = m.get("size_vram") or 0
        pct = round(100 * vram / total) if total else 0
        out.append({"name": m.get("name", "?"), "total_bytes": total,
                    "vram_bytes": vram, "gpu_percent": pct})
    return out


def recommended_num_gpu(info: GPUInfo) -> int:
    """`options.num_gpu` for Ollama: -1 = offload every layer it can, 0 = CPU only.
    Ollama already auto-fits to VRAM, so -1 simply means 'use the GPU'."""
    return -1 if info.available else 0


# ---------------------------------------------------------------- diagnostics
def ollama_log_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "Ollama" / "server.log"


def backend_trouble() -> str:
    """Look at Ollama's own log for a GPU backend that loads but then crashes.

    On this class of machine (older NVIDIA driver + a CUDA build that assumes newer
    kernels) Ollama detects the GPU correctly and still dies with
    `CUDA error: device kernel image is invalid`. The Vulkan runner drives the same
    card fine, so point the user at it rather than at "buy a new GPU".
    Returns "" when nothing is wrong.
    """
    log = ollama_log_path()
    try:
        tail = log.read_text(encoding="utf-8", errors="replace")[-200_000:]
    except OSError:
        return ""
    if "device kernel image is invalid" not in tail and "CUDA error" not in tail:
        return ""
    return (
        "Ollama detects the GPU but its CUDA build crashes on this driver "
        "(\"CUDA error: device kernel image is invalid\").\n"
        "  Two ways out, both keep the GPU:\n"
        "    1. Update the NVIDIA driver, or\n"
        "    2. Run Ollama on its Vulkan backend, which works with this driver:\n"
        "         setx OLLAMA_LLM_LIBRARY vulkan\n"
        "       then restart Ollama and re-run `organizer gpu`.\n"
        "  Or set ORGANIZER_NUM_GPU=0 to stay on the CPU."
    )
