"""Sidecar runtime configuration.

Security defaults (docs/14): the sidecar binds to loopback only, requires a
per-session bearer token and allows only the desktop UI origins. LAN exposure
is an explicit opt-in.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field

from app.paths import user_data_dir as _user_data_dir

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

DEFAULT_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:1420",  # Vite dev server
    "http://127.0.0.1:1420",
    "tauri://localhost",  # Tauri production origin (macOS/Linux)
    "http://tauri.localhost",  # Tauri 2 default production origin (Windows)
    "https://tauri.localhost",  # Windows with useHttpsScheme enabled
)


def default_user_data_dir() -> str:
    """Per-user data directory, resolved in :mod:`app.paths`."""
    return str(_user_data_dir())


@dataclass(frozen=True)
class SidecarConfig:
    """Sidecar runtime configuration.

    Security notes:
    - The default binds to loopback only, where plaintext HTTP is local.
    - ``lan_mode`` exposes the API on the LAN. Because the bearer token then
      travels over plaintext HTTP, LAN mode additionally requires the explicit
      ``allow_insecure_lan=True`` (put a TLS terminator in front in production).
    """

    host: str = "127.0.0.1"
    port: int = 8765
    session_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    lan_mode: bool = False
    allow_insecure_lan: bool = False
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    models_dir: str = ""
    catalog_path: str = ""
    routing_path: str = ""
    projects_dir: str = ""
    jobs_dir: str = ""
    datasets_dir: str = ""
    data_dir: str = ""
    job_workers: int = 1

    def __post_init__(self) -> None:
        if self.job_workers < 1:
            raise ValueError("job_workers must be >= 1")
        if not self.lan_mode and self.host not in LOOPBACK_HOSTS:
            raise ValueError(
                f"host {self.host!r} is not loopback; set lan_mode=True explicitly to allow it"
            )
        if (
            self.lan_mode
            and self.host not in LOOPBACK_HOSTS
            and not self.allow_insecure_lan
        ):
            raise ValueError(
                "lan_mode without TLS exposes the session token over plaintext HTTP; "
                "terminate HTTPS first or set allow_insecure_lan=True on a trusted network"
            )
        if len(self.session_token) < 16:
            raise ValueError("session token must be at least 16 characters")

    @property
    def resolved_data_dir(self) -> str:
        """Folder of the settings file and the logs."""
        return self.data_dir or default_user_data_dir()

    @property
    def resolved_models_dir(self) -> str:
        return self.models_dir or os.path.join(default_user_data_dir(), "models")

    @property
    def resolved_projects_dir(self) -> str:
        return self.projects_dir or os.path.join(default_user_data_dir(), "projects")

    @property
    def resolved_jobs_dir(self) -> str:
        return self.jobs_dir or os.path.join(default_user_data_dir(), "jobs")

    @property
    def resolved_datasets_dir(self) -> str:
        return self.datasets_dir or os.path.join(default_user_data_dir(), "datasets")

    @property
    def resolved_temp_dir(self) -> str:
        from app.paths import temp_dir

        return str(temp_dir())

    @classmethod
    def from_env(cls) -> SidecarConfig:
        try:
            job_workers = int(os.environ.get("VECTORFORGE_JOB_WORKERS", "1"))
        except ValueError:
            job_workers = 1
        return cls(
            host=os.environ.get("VECTORFORGE_HOST", "127.0.0.1"),
            port=int(os.environ.get("VECTORFORGE_PORT", "8765")),
            session_token=os.environ.get(
                "VECTORFORGE_SESSION_TOKEN", secrets.token_urlsafe(32)
            ),
            lan_mode=os.environ.get("VECTORFORGE_LAN_MODE", "0") == "1",
            allow_insecure_lan=os.environ.get("VECTORFORGE_ALLOW_INSECURE_LAN", "0") == "1",
            models_dir=os.environ.get("VECTORFORGE_MODELS_DIR", ""),
            catalog_path=os.environ.get("VECTORFORGE_MODEL_CATALOG", ""),
            routing_path=os.environ.get("VECTORFORGE_ROUTING_CONFIG", ""),
            projects_dir=os.environ.get("VECTORFORGE_PROJECTS_DIR", ""),
            jobs_dir=os.environ.get("VECTORFORGE_JOBS_DIR", ""),
            datasets_dir=os.environ.get("VECTORFORGE_DATASETS_DIR", ""),
            job_workers=job_workers,
        )
