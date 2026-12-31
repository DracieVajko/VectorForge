"""``agent doctor`` and ``agent setup``."""

from __future__ import annotations

import platform
import shutil
import sys
from pathlib import Path
from typing import Any

from app import __version__
from app.agent import integrate as integration
from app.agent import providers as provider_store
from app.agent.client import Backend, BackendError, find_running
from app.agent.discovery import read_discovery
from app.agent.settings_defaults import write_default_settings
from app.engines.vectorize import find_cli_executable
from app.paths import find_tesseract

PROFILES = ("minimal", "recommended", "full")
RECOMMENDED_MAX_BYTES = 1024**3
SELF = "vectorforge-sidecar agent"


def doctor(data_dir: Path, backend: Backend | None, backend_error: str = "") -> dict[str, Any]:
    problems: list[dict[str, str]] = []
    report: dict[str, Any] = {
        "version": __version__,
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "data_dir": str(data_dir),
    }
    usage = shutil.disk_usage(data_dir if data_dir.exists() else data_dir.anchor or "/")
    report["disk_free_gb"] = round(usage.free / 1024**3, 1)
    if usage.free < 2 * 1024**3:
        problems.append({"id": "disk_low", "message": "less than 2 GB free for models and jobs",
                         "fix": "free disk space"})

    cli = find_cli_executable()
    tesseract = find_tesseract()
    report["components"] = {
        "geometry_cli": str(cli) if cli else None,
        "tesseract_ocr": tesseract,
    }
    if cli is None:
        problems.append({
            "id": "geometry_cli_missing",
            "message": "native vectorforge CLI not found (mono tracing is slower without it)",
            "fix": "reinstall the app, or from source: cargo build -p vectorforge-cli --release",
        })
    if tesseract is None:
        problems.append({
            "id": "tesseract_missing",
            "message": "Tesseract OCR not found; text recognition is off",
            "fix": "winget install UB-Mannheim.TesseractOCR (or set VECTORFORGE_TESSERACT)",
        })

    # agent.json can outlive a killed engine; only a live /health counts.
    report["app_running"] = read_discovery(data_dir) is not None and find_running(data_dir) is not None
    if backend is None:
        report["engine"] = {"ok": False, "error": backend_error}
        problems.append({"id": "engine_unreachable", "message": backend_error or "engine down",
                         "fix": "start VectorForge, or check logs/agent-sidecar.log"})
    else:
        try:
            report["engine"] = {"ok": True, **backend.request("GET", "/health")}
            report["hardware"] = backend.request("GET", "/api/v1/hardware")
            models = backend.request("GET", "/api/v1/models")
            installed = {m["id"] for m in models.get("installed", [])}
            report["models"] = {
                "available": len(models.get("available", [])),
                "compatible": models.get("compatible", []),
                "installed": sorted(installed),
            }
            missing = [m for m in models.get("compatible", []) if m not in installed]
            if missing:
                problems.append({"id": "models_missing",
                                 "message": f"compatible models not installed: {missing}",
                                 "fix": f"{SELF} setup --profile recommended --yes"})
        except BackendError as exc:
            report["engine"] = {"ok": False, "error": str(exc)}
            problems.append({"id": "engine_error", "message": str(exc),
                             "fix": "restart VectorForge"})

    report["providers"] = provider_store.list_providers(data_dir)
    for item in report["providers"]:
        if (item["key_env"] or item["key_file"]) and not item["has_key"]:
            problems.append({"id": f"provider_key_missing:{item['name']}",
                             "message": f"provider {item['name']} has no readable key",
                             "fix": f"{SELF} providers set {item['name']} --ask"})
    report["integrations"] = integration.status()
    if not any(report["integrations"].values()):
        problems.append({"id": "not_integrated",
                         "message": "the MCP server is not registered in any harness",
                         "fix": f"{SELF} integrate all --write"})
    report["problems"] = problems
    report["ok"] = not [p for p in problems if p["id"] in ("engine_unreachable", "engine_error")]
    return report


def plan(backend: Backend, data_dir: Path, profile: str) -> dict[str, Any]:
    if profile not in PROFILES:
        raise ValueError(f"profile must be one of {PROFILES}")
    models = backend.request("GET", "/api/v1/models")
    installed = {m["id"] for m in models.get("installed", [])}
    compatible = set(models.get("compatible", []))
    downloads = []
    for model in models.get("available", []):
        if model["id"] in installed or model["id"] not in compatible or profile == "minimal":
            continue
        size = int(model.get("size_bytes") or 0)
        if profile == "recommended" and size > RECOMMENDED_MAX_BYTES:
            continue
        downloads.append({"model": model["id"], "size_bytes": size})
    total = sum(d["size_bytes"] for d in downloads)
    free = shutil.disk_usage(data_dir if data_dir.exists() else data_dir.anchor or "/").free
    return {
        "profile": profile,
        "steps": [
            "write default settings if none exist",
            *[f"download model {d['model']} ({d['size_bytes'] / 1024**2:.0f} MB)"
              for d in downloads],
            "run doctor",
        ],
        "downloads": downloads,
        "download_bytes": total,
        "disk_free_bytes": free,
        "fits_on_disk": total * 1.2 < free,
        "notes": [
            "Tesseract OCR is a separate program; doctor prints the install command.",
            "The engine starts with the app (or on demand for agents); no service to register.",
        ],
    }


def setup(
    backend: Backend, data_dir: Path, profile: str, *, yes: bool, progress: Any = None
) -> dict[str, Any]:
    the_plan = plan(backend, data_dir, profile)
    if not yes:
        return {"dry_run": True, **the_plan, "next": f"{SELF} setup --profile {profile} --yes"}
    if not the_plan["fits_on_disk"]:
        return {"ok": False, "error": "not enough free disk space", **the_plan}
    say = progress or (lambda message: print(message, file=sys.stderr, flush=True))
    done: list[str] = []
    if write_default_settings(backend):
        done.append("settings: defaults written")
    for item in the_plan["downloads"]:
        say(f"downloading {item['model']} ...")
        backend.request("POST", f"/api/v1/models/{item['model']}/install")
        say(f"installed {item['model']}")
        done.append(f"model {item['model']} installed")
    from app.agent.audit import audit

    audit(data_dir, "setup", {"profile": profile}, "; ".join(done) or "nothing to do")
    return {"ok": True, "done": done, "doctor": doctor(data_dir, backend)}
