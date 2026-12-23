"""Best-effort hardware detection for the Model Center.

Uses only the standard library. GPU/NPU information is deliberately
best-effort: when it cannot be detected the profile reports no GPUs rather
than guessing, and the Model Center offers CPU-compatible options.
"""

from __future__ import annotations

import ctypes
import logging
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

from app.models.catalog import ModelManifest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GpuInfo:
    name: str
    vram_gb: float
    backend: str  # cuda, vulkan, metal, directml, rocm, openvino, unknown


@dataclass(frozen=True)
class RuntimeInfo:
    """An inference runtime found on this machine.

    ``available`` says whether it can actually be used (the driver or the
    package is present), ``detail`` carries the version or provider names.
    """

    name: str
    available: bool
    detail: str = ""


@dataclass(frozen=True)
class HardwareProfile:
    cpu: str
    cores: int
    ram_gb: float
    gpus: tuple[GpuInfo, ...] = field(default_factory=tuple)
    npu: bool = False
    storage_free_gb: float = 0.0
    runtimes: tuple[RuntimeInfo, ...] = field(default_factory=tuple)

    @property
    def max_vram_gb(self) -> float:
        return max((g.vram_gb for g in self.gpus), default=0.0)

    @property
    def available_runtimes(self) -> tuple[str, ...]:
        return tuple(r.name for r in self.runtimes if r.available)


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
    except (OSError, ValueError, AttributeError) as exc:
        logger.debug("physical memory detection unavailable: %s", exc)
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
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        logger.debug("GPU detection unavailable: %s", exc)
    return tuple(gpus)


def _first_line(output: str) -> str:
    return (output or "").strip().splitlines()[0].strip() if (output or "").strip() else ""


def detect_runtimes(
    *,
    which: Callable[[str], str | None] = shutil.which,
    run: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    find_spec: Callable[[str], object | None] | None = None,
) -> tuple[RuntimeInfo, ...]:
    """Discover usable inference runtimes (never raises).

    A GPU name alone says nothing about what can run: an AMD card without ROCm
    is not a ROCm device. Each runtime is checked by its own tool or package.
    """
    import importlib.util
    import json
    from pathlib import Path

    find_spec = find_spec or importlib.util.find_spec
    runtimes: list[RuntimeInfo] = []

    def execute(command: list[str]) -> str:
        try:
            result = run(command, capture_output=True, text=True, timeout=15, check=False)
            return result.stdout or ""
        except (OSError, subprocess.SubprocessError):
            return ""

    if which("nvidia-smi"):
        output = execute(
            ["nvidia-smi", "--query-gpu=driver_version", "--format=csv,noheader"]
        )
        runtimes.append(RuntimeInfo("cuda", True, f"driver {_first_line(output)}"))
    else:
        runtimes.append(RuntimeInfo("cuda", False, "nvidia-smi not found"))

    if which("rocminfo") or which("rocm-smi"):
        tool = which("rocminfo") or which("rocm-smi") or "rocm-smi"
        output = execute([tool, "--version"])
        runtimes.append(RuntimeInfo("rocm", True, _first_line(output) or tool))
    else:
        runtimes.append(RuntimeInfo("rocm", False, "rocm tools not found"))

    vulkan = which("vulkaninfo")
    runtimes.append(RuntimeInfo("vulkan", vulkan is not None, vulkan or "vulkaninfo not found"))

    if sys.platform == "win32":
        directml = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "DirectML.dll"
        runtimes.append(RuntimeInfo("directml", directml.is_file(), str(directml)))
    elif sys.platform == "darwin":
        runtimes.append(RuntimeInfo("metal", True, "Metal framework"))
        runtimes.append(RuntimeInfo("coreml", True, "Core ML framework"))
        mlx = find_spec("mlx") is not None
        runtimes.append(RuntimeInfo("mlx", mlx, "mlx package" if mlx else "mlx not installed"))
    else:
        runtimes.append(RuntimeInfo("directml", False, "Windows only"))

    openvino = find_spec("openvino") is not None
    runtimes.append(
        RuntimeInfo("openvino", openvino, "openvino package" if openvino else "not installed")
    )

    if find_spec("onnxruntime") is not None:
        try:
            import onnxruntime

            providers = ", ".join(onnxruntime.get_available_providers())
            runtimes.append(RuntimeInfo("onnxruntime", True, providers))
        except Exception:  # noqa: BLE001 - a broken install is just unavailable
            runtimes.append(RuntimeInfo("onnxruntime", False, "import failed"))
    else:
        runtimes.append(RuntimeInfo("onnxruntime", False, "not installed"))

    json.dumps([r.__dict__ for r in runtimes])  # stays API-serializable
    return tuple(runtimes)


@lru_cache(maxsize=1)
def _hardware_without_storage() -> HardwareProfile:
    """CPU, RAM, GPUs and runtimes: expensive (subprocesses), stable per process."""
    return HardwareProfile(
        cpu=platform.processor() or platform.machine() or "unknown",
        cores=os.cpu_count() or 1,
        ram_gb=_total_ram_gb(),
        gpus=_detect_gpus(),
        npu=False,  # detection arrives with the runtime backends (Phase 3)
        runtimes=detect_runtimes(),
    )


def detect_hardware(storage_path: str | Path | None = None) -> HardwareProfile:
    """Detect the local hardware profile (never raises).

    The static parts are cached: probing PowerShell, nvidia-smi, rocm-smi and
    the runtime packages on every /hardware or /models request was seconds of
    latency. Free disk space is cheap and still measured each call.
    """
    free = 0.0
    try:
        target = Path(storage_path) if storage_path else Path.home()
        while not target.exists() and target != target.parent:
            target = target.parent
        free = round(shutil.disk_usage(target).free / 1024**3, 1)
    except OSError as exc:
        logger.debug("free disk detection unavailable: %s", exc)

    base = _hardware_without_storage()
    return replace(base, storage_free_gb=free)


def clear_hardware_cache() -> None:
    """Drop the cached profile (after a driver install or in tests)."""
    _hardware_without_storage.cache_clear()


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
