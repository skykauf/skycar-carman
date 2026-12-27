"""Pick a compute device without assuming a particular GPU host."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ComputeDevice:
    name: str
    backend: str
    detail: str

    @property
    def uses_gpu(self) -> bool:
        return self.backend in {"cuda", "mps"}


def select_device(prefer: str | None = None) -> ComputeDevice:
    """Return cuda, mps, or cpu.

    ``prefer`` may be ``auto``, ``cpu``, ``cuda``, or ``mps``. A missing GPU
    or a missing torch install falls back to the CPU. The process never
    contacts a remote accelerator.
    """
    requested = (prefer or os.environ.get("SKYCAR_DEVICE") or "auto").strip().lower()
    if requested not in {"auto", "cpu", "cuda", "mps"}:
        requested = "auto"

    if requested == "cpu":
        return ComputeDevice("cpu", "cpu", "CPU requested")

    torch = _torch()
    if torch is None:
        if requested in {"cuda", "mps"}:
            return ComputeDevice("cpu", "cpu", f"{requested} requested but torch is not installed")
        return ComputeDevice("cpu", "cpu", "torch is not installed; CPU path")

    if requested in {"auto", "cuda"} and torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        return ComputeDevice("cuda", "cuda", name)

    mps = getattr(getattr(torch, "backends", None), "mps", None)
    if requested in {"auto", "mps"} and mps is not None and mps.is_available():
        return ComputeDevice("mps", "mps", "Apple GPU")

    if requested == "cuda":
        return ComputeDevice("cpu", "cpu", "CUDA requested but not available")
    if requested == "mps":
        return ComputeDevice("cpu", "cpu", "MPS requested but not available")
    return ComputeDevice("cpu", "cpu", "no GPU visible to this process")


def _torch():
    try:
        import torch
    except ImportError:
        return None
    return torch
