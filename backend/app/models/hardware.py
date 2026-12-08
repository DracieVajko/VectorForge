"""Best-effort hardware detection for the Model Center.

Uses only the standard library. GPU/NPU information is deliberately
best-effort: when it cannot be detected the profile reports no GPUs rather
than guessing, and the Model Center offers CPU-compatible options.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from app.models.catalog import ModelManifest


@dataclass(frozen=True)
class GpuInfo:
    name: str
    vram_gb: float
    backend: str  # cuda, vulkan, metal, directml, rocm, openvino, unknown


@dataclass(frozen=True)
class HardwareProfile:
    cpu: str
    cores: int
    ram_gb: float
    gpus: tuple[GpuInfo, ...] = field(default_factory=tuple)
    npu: bool = False
    storage_free_gb: float = 0.0

    @property
    def max_vram_gb(self) -> float:
        return max((g.vram_gb for g in self.gpus), default=0.0)


def _total_ram_gb() -> float:
    try:
        if sys.platform == "win32":
            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong),
                    ("memory_load", ctypes.c_ulong),
                    ("total_phys", ctypes.c_ulonglong),
                    ("avail_phys", ctypes.c_ulonglong),
                    ("total_page", ctypes.c_ulonglong),
                    ("avail_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong),
                    ("avail_virtual", ctypes.c_ulonglong),
                    ("avail_extended_virtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.length = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return round(status.total_phys / 1024**3, 1)
        else:
            page = os.sysconf("SC_PAGE_SIZE")
            pages = os.sysconf("SC_PHYS_PAGES")
            return round(page * pages / 1024**3, 1)
    except (OSError, ValueError, AttributeError):
        pass
    return 0.0


def _detect_gpus() -> tuple[GpuInfo, ...]:
    gpus: list[GpuInfo] = []
    try:
        if sys.platform == "win32":
            result = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM | ConvertTo-Json -Compress",
                ],
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
            import json

            data = json.loads(result.stdout or "[]")
            if isinstance(data, dict):
                data = [data]
            for item in data:
                name = str(item.get("Name", "GPU"))
                vram = float(item.get("AdapterRAM") or 0) / 1024**3
                backend = (
                    "cuda"
                    if "nvidia" in name.lower()
                    else "rocm"
                    if "amd" in name.lower() or "radeon" in name.lower()
                    else "directml"
                )
                gpus.append(GpuInfo(name=name, vram_gb=round(vram, 1), backend=backend))
        elif sys.platform == "darwin":
            gpus.append(GpuInfo(name="Apple GPU", vram_gb=0.0, backend="metal"))
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return tuple(gpus)


def detect_hardware(storage_path: str | Path | None = None) -> HardwareProfile:
    """Detect the local hardware profile (never raises)."""
    free = 0.0
    try:
        target = Path(storage_path) if storage_path else Path.home()
        while not target.exists() and target != target.parent:
            target = target.parent
        free = round(shutil.disk_usage(target).free / 1024**3, 1)
    except OSError:
        pass

    return HardwareProfile(
        cpu=platform.processor() or platform.machine() or "unknown",
        cores=os.cpu_count() or 1,
        ram_gb=_total_ram_gb(),
        gpus=_detect_gpus(),
        npu=False,  # detection arrives with the runtime backends (Phase 3)
        storage_free_gb=free,
    )


def compatible_models(
    models: list[ModelManifest] | tuple[ModelManifest, ...],
    hardware: HardwareProfile,
) -> list[ModelManifest]:
    """Filter models that fit the detected RAM/VRAM (unknown values = 0)."""
    return [
        model
        for model in models
        if model.min_ram_gb <= hardware.ram_gb
        and model.min_vram_gb <= hardware.max_vram_gb
    ]
