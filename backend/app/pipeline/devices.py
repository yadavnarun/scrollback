"""Where the PyTorch models (TransNetV2 shot detection, EasyOCR, Demucs vocal separation) run.

Configured per step with `device: auto | cpu | cuda | mps` (`pipeline.steps.visual.device`,
`pipeline.steps.transcribe.device`). `auto` picks an NVIDIA GPU if PyTorch sees one, else the Apple GPU (MPS), else
the CPU. Asking for a GPU that isn't there falls back to the CPU with a warning instead of failing every save.
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Literal

log = logging.getLogger("scrollback.devices")

TorchDevice = Literal["auto", "cpu", "cuda", "mps"]
_warned: set[str] = set()


def _available() -> tuple[bool, bool]:
    try:
        import torch
    except Exception:  # noqa: BLE001 — no torch at all: CPU-only code paths
        return False, False
    cuda = bool(torch.cuda.is_available())
    try:
        mps = bool(torch.backends.mps.is_available())
    except Exception:  # noqa: BLE001
        mps = False
    return cuda, mps


def torch_device(preference: str | None = "auto") -> str:
    """The torch device to use for `preference` (None / "auto" = best available)."""
    pref = (preference or "auto").lower()
    cuda, mps = _available()
    if pref == "auto":
        return "cuda" if cuda else "mps" if mps else "cpu"
    if pref == "cuda" and not cuda or pref == "mps" and not mps:
        if pref not in _warned:
            _warned.add(pref)
            log.warning("device %r was asked for but isn't available here; using the CPU", pref)
        return "cpu"
    if pref not in ("cpu", "cuda", "mps"):
        raise ValueError(f"unknown torch device {preference!r} (auto, cpu, cuda or mps)")
    return pref


def empty_cache(device: str) -> None:
    """Give cached GPU memory back between long inputs (no-op on the CPU)."""
    try:
        import torch

        if device == "mps":
            torch.mps.empty_cache()
        elif device == "cuda":
            torch.cuda.empty_cache()
    except Exception:  # noqa: BLE001
        pass


_GPU_LOCK = threading.Lock()


@contextmanager
def gpu_section(device: str):
    """Hold the PyTorch GPU while a model runs on it: visual (shot detection, OCR) runs on the side lane while the job
    thread transcribes, and two threads driving the same torch GPU (Demucs and EasyOCR) at once isn't safe on MPS and
    only contends on CUDA. CPU work, and MLX Whisper (not torch), never waits for it."""
    if device not in ("cuda", "mps"):
        yield
        return
    with _GPU_LOCK:
        yield
