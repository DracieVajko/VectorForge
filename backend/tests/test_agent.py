"""Agent interface: tools, secrets, integrate, discovery and an MCP smoke test."""

from __future__ import annotations

import json
import os
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.agent import integrate as integration
from app.agent import providers as provider_store
from app.agent.audit import AUDIT_FILE
from app.agent.cli import main as cli_main
from app.agent.client import BackendError
from app.agent.discovery import read_discovery, remove_discovery, write_discovery
from app.agent.ops import doctor, plan, setup
from app.agent.tools import TOOL_NAMES, WRITE_TOOLS, AgentTools
from app.config import SidecarConfig
from app.main import create_app

SECRET = "sk-test-NEVER-PRINT-ME-0123456789"
TOKEN = "t" * 32


class AppBackend:
    """The real sidecar app in-process, behind the Backend interface."""

    def __init__(self, tmp: Path) -> None:
        config = SidecarConfig(
            session_token=TOKEN,
            data_dir=str(tmp / "data"),
            models_dir=str(tmp / "models"),
            projects_dir=str(tmp / "projects"),
            jobs_dir=str(tmp / "jobs"),
            datasets_dir=str(tmp / "datasets"),
        )
        self.client = TestClient(create_app(config), base_url="http://127.0.0.1")
        self.client.__enter__()

    def request(self, method: str, path: str, body: Any = None, *, raw: bool = False) -> Any:
        response = self.client.request(
            method, path, json=body, headers={"Authorization": f"Bearer {TOKEN}"}
        )
        if response.status_code >= 400:
            raise BackendError(response.status_code, f"HTTP {response.status_code}: "
                               f"{response.text[:300]}")
        if raw:
            return response.content
        return response.json() if response.content else None


class FakeBackend:
    """Scripted answers, for paths the real app can't reach offline."""

    def __init__(self, answers: dict[tuple[str, str], Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str]] = []

    def request(self, method: str, path: str, body: Any = None, *, raw: bool = False) -> Any:
        self.calls.append((method, path))
        return self.answers[(method, path)]


@pytest.fixture
def backend(tmp_path: Path) -> AppBackend:
    return AppBackend(tmp_path)


@pytest.fixture
def tools(backend: AppBackend, tmp_path: Path) -> AgentTools:
    return AgentTools(backend, tmp_path / "data")


@pytest.fixture
def picture(tmp_path: Path) -> Path:
    image = Image.new("RGB", (64, 64), "white")
    for x in range(16, 48):
        for y in range(16, 48):
            image.putpixel((x, y), (200, 20, 20))
    path = tmp_path / "logo.png"
    image.save(path)
    return path


@pytest.fixture
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    for var in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setattr(integration, "_home", lambda: home)
    return home


# ---- tools ------------------------------------------------------------------


def test_every_tool_has_a_description() -> None:
    for name in TOOL_NAMES:
        assert (getattr(AgentTools, name).__doc__ or "").strip(), name
    assert {"vectorize_image", "delete_project", "install_model"} <= WRITE_TOOLS
    assert "list_models" not in WRITE_TOOLS


def test_read_tools(tools: AgentTools) -> None:
    caps = tools.capabilities()
    assert caps["version"] and "vectorize_image" in caps["tools"]
    assert tools.status()["status"] == "ok"
    for name in ("hardware", "list_engines", "list_models", "list_providers", "get_settings",
                 "list_projects", "export_formats", "list_datasets", "temp_status", "list_jobs"):
        assert isinstance(getattr(tools, name)(), dict), name


@pytest.mark.requires_cli
def test_vectorize_job_writes_svg_and_audits(
    tools: AgentTools, picture: Path, tmp_path: Path
) -> None:
    out = tmp_path / "logo.svg"
    result = tools.vectorize_image(str(picture), str(out), mode="color", timeout=120)
    assert result["status"] == "completed", result
    assert out.read_text(encoding="utf-8").lstrip().startswith("<")
    assert result["output_path"] == str(out)
    status = tools.job_status(result["job_id"])
    assert status["status"] == "completed"
    assert "<svg" not in json.dumps(status)
    log = (tmp_path / "data" / AUDIT_FILE).read_text(encoding="utf-8")
    assert "vectorize_image" in log

    pdf = tmp_path / "logo.pdf"
    converted = tools.convert_svg(str(out), str(pdf), format="pdf")
    assert pdf.read_bytes().startswith(b"%PDF") and converted["bytes"] > 0


@pytest.mark.requires_cli
def test_no_wait_returns_job_id(tools: AgentTools, picture: Path, tmp_path: Path) -> None:
    result = tools.vectorize_image(str(picture), str(tmp_path / "a.svg"), wait=False)
    assert result["job_id"] and "job_wait" in result["next"]
    done = tools.job_wait(result["job_id"], timeout=120, output_path=str(tmp_path / "a.svg"))
    assert done["finished"]


def test_paths_are_checked(tools: AgentTools, picture: Path, tmp_path: Path) -> None:
    from app.agent.tools import ToolError

    with pytest.raises(ToolError):
        tools.vectorize_image("relative.png")
    existing = tmp_path / "exists.svg"
    existing.write_text("x")
    with pytest.raises(ToolError, match="overwrite"):
        tools.vectorize_image(str(picture), str(existing))


def test_risky_tools_need_confirm(tools: AgentTools) -> None:
    project = tools.create_project("demo")
    plan_only = tools.delete_project(project["project_id"])
    assert plan_only["dry_run"]
    assert any(p["project_id"] == project["project_id"]
               for p in tools.list_projects()["projects"])
    assert tools.delete_project(project["project_id"], confirm=True)["deleted"]
    assert tools.clean_temp()["dry_run"]
    assert tools.delete_job("x")["dry_run"]
    assert tools.delete_model("x")["dry_run"]


def test_large_download_needs_confirm(tmp_path: Path) -> None:
    fake = FakeBackend({
        ("GET", "/api/v1/models"): {"available": [{"id": "big", "size_bytes": 3 * 1024**3},
                                                  {"id": "small", "size_bytes": 10}]},
        ("POST", "/api/v1/models/big/install"): {"id": "big"},
        ("POST", "/api/v1/models/small/install"): {"id": "small"},
    })
    tools = AgentTools(fake, tmp_path)
    assert tools.install_model("big")["dry_run"]
    assert ("POST", "/api/v1/models/big/install") not in fake.calls
    assert tools.install_model("big", confirm=True) == {"id": "big"}
    assert tools.install_model("small") == {"id": "small"}


def test_setup_plan_and_run(tmp_path: Path, fake_home: Path) -> None:
    fake = FakeBackend({
        ("GET", "/api/v1/models"): {"available": [{"id": "m1", "size_bytes": 100},
                                                  {"id": "huge", "size_bytes": 5 * 1024**3}],
                                    "compatible": ["m1", "huge"], "installed": []},
        ("GET", "/api/v1/settings"): {"revision": 0, "engine": {}, "ui": {}},
        ("PUT", "/api/v1/settings"): {"revision": 1},
        ("POST", "/api/v1/models/m1/install"): {"id": "m1"},
        ("GET", "/health"): {"status": "ok"},
        ("GET", "/api/v1/hardware"): {},
    })
    assert [d["model"] for d in plan(fake, tmp_path, "recommended")["downloads"]] == ["m1"]
    assert plan(fake, tmp_path, "minimal")["downloads"] == []
    assert len(plan(fake, tmp_path, "full")["downloads"]) == 2
    dry = setup(fake, tmp_path, "recommended", yes=False)
    assert dry["dry_run"] and ("POST", "/api/v1/models/m1/install") not in fake.calls
    done = setup(fake, tmp_path, "recommended", yes=True, progress=lambda _m: None)
    assert done["ok"] and "model m1 installed" in done["done"]


def test_doctor_reports_problems_with_fixes(tools: AgentTools, tmp_path: Path,
                                            fake_home: Path) -> None:
    report = doctor(tmp_path / "data", tools.backend)
    assert report["ok"] and report["engine"]["ok"]
    assert all(p["fix"] for p in report["problems"])
    down = doctor(tmp_path / "data", None, "not running")
    assert not down["ok"]
    assert any(p["id"] == "engine_unreachable" for p in down["problems"])


# ---- secrets ----------------------------------------------------------------


def test_key_value_never_appears_in_any_output(
    tools: AgentTools, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], fake_home: Path,
) -> None:
    data = tmp_path / "data"
    monkeypatch.setenv("VF_TEST_KEY", SECRET)
    monkeypatch.setenv("VECTORFORGE_USER_DATA_DIR", str(data))
    key_file = tmp_path / "key.txt"
    key_file.write_text(SECRET)
    outputs: list[str] = []
    outputs.append(json.dumps(provider_store.set_provider(
        data, "cloud", base_url="https://api.example.invalid/v1", key_env="VF_TEST_KEY")))
    outputs.append(json.dumps(provider_store.set_provider(
        data, "filed", base_url="http://127.0.0.1:9/v1", key_file=str(key_file))))
    outputs.append(json.dumps(tools.list_providers()))
    outputs.append(json.dumps(tools.capabilities()))
    outputs.append(json.dumps(doctor(data, tools.backend)))
    assert cli_main(["providers", "list"]) == 0
    cli_main(["providers", "test", "filed"])  # port 9: refused, nothing is called remotely
    outputs.append(capsys.readouterr().out)
    outputs.append((data / provider_store.STORE_FILE).read_text(encoding="utf-8"))
    tools.update_settings({"request_log": False})
    outputs.append((data / AUDIT_FILE).read_text(encoding="utf-8"))
    for text in outputs:
        assert SECRET not in text
    assert tools.list_providers()["configured"][0]["has_key"] is True


def test_provider_test_uses_key_without_returning_it(tmp_path: Path) -> None:
    seen: dict[str, str] = {}

    class Transport:
        def request(self, method: str, url: str, headers: Any, body: Any = None) -> Any:
            seen.update(headers)
            return 200, b'{"data": []}'

    key_file = tmp_path / "k"
    key_file.write_text(SECRET)
    provider_store.set_provider(tmp_path, "local", base_url="http://localhost:1/v1",
                                key_file=str(key_file))
    result = provider_store.test_provider(tmp_path, "local", transport=Transport())
    assert result == {"name": "local", "available": True}
    assert seen["Authorization"] == f"Bearer {SECRET}"


def test_provider_validation(tmp_path: Path) -> None:
    with pytest.raises(provider_store.ProviderConfigError):
        provider_store.set_provider(tmp_path, "x", base_url="http://remote.example/v1")
    with pytest.raises(provider_store.ProviderConfigError):
        provider_store.set_provider(tmp_path, "x", base_url="https://a.example",
                                    key_env="not a var name")
    provider_store.set_provider(tmp_path, "x", base_url="https://a.example")
    assert provider_store.remove_provider(tmp_path, "x")


# ---- integrate --------------------------------------------------------------


def test_integrate_prints_snippet_without_write(fake_home: Path) -> None:
    result = integration.integrate("cursor")
    assert "vectorforge" in result["targets"][0]["snippet"]
    assert not (fake_home / ".cursor" / "mcp.json").exists()


def test_integrate_merges_backs_up_and_removes(fake_home: Path) -> None:
    config = fake_home / ".claude.json"
    config.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}))
    result = integration.integrate("claude-code", write=True)["targets"][0]
    assert result["changed"] and Path(result["backup"]).exists()
    data = json.loads(config.read_text())
    assert data["keep"] == 1 and "other" in data["mcpServers"]
    assert data["mcpServers"]["vectorforge"]["args"][-2:] == ["agent", "mcp"]
    assert (fake_home / ".claude" / "skills" / "vectorforge" / "SKILL.md").is_file()
    assert integration.status()["claude-code"]
    integration.integrate("claude-code", remove=True)
    data = json.loads(config.read_text())
    assert "vectorforge" not in data["mcpServers"] and "other" in data["mcpServers"]
    assert not (fake_home / ".claude" / "skills" / "vectorforge").exists()


def test_integrate_codex_and_opencode(fake_home: Path) -> None:
    codex = fake_home / ".codex" / "config.toml"
    codex.parent.mkdir()
    codex.write_text('model = "x"\n\n[mcp_servers.other]\ncommand = "y"\n')
    opencode = fake_home / ".config" / "opencode" / "opencode.json"
    opencode.parent.mkdir(parents=True)
    opencode.write_text(json.dumps({"mcp": {"other": {"type": "local"}}}))
    results = integration.integrate("all", write=True)
    names = {r["target"] for r in results["targets"]}
    assert {"codex", "opencode"} <= names
    assert "cursor" not in names and "claude-code" not in names  # not installed
    parsed = tomllib.loads(codex.read_text())
    assert parsed["model"] == "x" and set(parsed["mcp_servers"]) == {"other", "vectorforge"}
    assert json.loads(opencode.read_text())["mcp"]["vectorforge"]["type"] == "local"
    integration.integrate("all", write=True)  # idempotent
    assert codex.read_text().count("[mcp_servers.vectorforge]") == 1
    integration.integrate("codex", remove=True)
    assert "vectorforge" not in tomllib.loads(codex.read_text())["mcp_servers"]


def test_integrate_refuses_broken_files(fake_home: Path) -> None:
    config = fake_home / ".cursor" / "mcp.json"
    config.parent.mkdir()
    config.write_text("{broken")
    with pytest.raises(integration.IntegrateError):
        integration.integrate("cursor", write=True)
    assert config.read_text() == "{broken"


# ---- discovery --------------------------------------------------------------


def test_discovery_round_trip(tmp_path: Path) -> None:
    write_discovery(tmp_path, host="127.0.0.1", port=1234, token=TOKEN, version="1")
    raw = (tmp_path / "agent.json").read_text()
    assert TOKEN not in raw
    found = read_discovery(tmp_path)
    assert found is not None and found.port == 1234 and found.token() == TOKEN
    assert found.pid == os.getpid()
    remove_discovery(tmp_path)
    assert read_discovery(tmp_path) is None


# ---- end to end over MCP stdio ----------------------------------------------


@pytest.mark.requires_cli
def test_mcp_stdio_smoke(tmp_path: Path, picture: Path) -> None:
    import anyio
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    backend_dir = Path(__file__).resolve().parents[1]
    env = dict(os.environ, VECTORFORGE_USER_DATA_DIR=str(tmp_path / "data"))
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(backend_dir / "sidecar_entry.py"), "agent", "mcp"],
        env=env,
        cwd=str(backend_dir),
    )
    out = tmp_path / "smoke.svg"

    async def run() -> None:
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {tool.name for tool in listed.tools}
            assert {"capabilities", "vectorize_image", "job_wait"} <= names
            status = await session.call_tool("status", {})
            assert '"ok"' in status.content[0].text
            started = await session.call_tool(
                "vectorize_image",
                {"input_path": str(picture), "output_path": str(out), "wait": False},
            )
            job_id = json.loads(started.content[0].text)["job_id"]
            waited = await session.call_tool(
                "job_wait", {"job_id": job_id, "timeout": 120, "output_path": str(out)}
            )
            assert json.loads(waited.content[0].text)["status"] == "completed"

    anyio.run(run)
    assert out.is_file()
