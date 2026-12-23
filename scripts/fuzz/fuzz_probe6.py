"""Debug round 6: schemas, contracts, frontend assets, documentation.

Run: backend/.venv/Scripts/python scripts/fuzz/fuzz_probe6.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from fuzz_common import Harness


def main() -> None:
    h = Harness()

    print("== 1. shared schemas are valid JSON ==")

    for name in ("vfd-manifest.schema.json", "workflow.example.json"):
        path = ROOT / "shared" / "schemas" / name
        h.check(f"{name} parses", lambda p=path: json.loads(p.read_text(encoding="utf-8")))


    def vfd_manifest_matches_model() -> None:
        from app.formats.vfd import FORMAT_VERSION, VFD_FORMAT

        schema = json.loads((ROOT / "shared" / "schemas" / "vfd-manifest.schema.json").read_text("utf-8"))
        assert schema["properties"]["format"]["const"] == VFD_FORMAT
        pattern = schema["properties"]["format_version"]["pattern"]
        import re

        assert re.match(pattern, FORMAT_VERSION), f"{FORMAT_VERSION} does not match {pattern}"


    h.check("VFD schema agrees with the code", vfd_manifest_matches_model)


    def workflow_example_is_valid() -> None:
        from app.core.workflow import parse_workflow

        data = json.loads((ROOT / "shared" / "schemas" / "workflow.example.json").read_text("utf-8"))
        workflow = parse_workflow(data)
        assert workflow.id == "logo-reconstruction-v1"
        assert workflow.topological_order()


    h.check("workflow example parses with the engine", workflow_example_is_valid)

    print("== 2. OpenAPI contract ==")


    def openapi_matches_routes() -> None:
        from app.main import create_app

        app = create_app()
        schema = app.openapi()
        paths = set(schema["paths"])
        expected = {
            "/health",
            "/api/v1/engines",
            "/api/v1/hardware",
            "/api/v1/models",
            "/api/v1/providers",
            "/api/v1/workflows/validate",
            "/api/v1/projects",
            "/api/v1/projects/{project_id}",
            "/api/v1/projects/{project_id}/export/svg",
            "/api/v1/projects/{project_id}/manual",
            "/api/v1/export/formats",
            "/api/v1/projects/{project_id}/export/{fmt}",
        }
        missing = expected - paths
        assert not missing, f"routes missing from OpenAPI: {missing}"


    h.check("OpenAPI lists every route", openapi_matches_routes)


    def openapi_typescript_is_current() -> None:
        ts_path = ROOT / "apps" / "desktop" / "src" / "services" / "api-types.ts"
        openapi_path = ROOT / "apps" / "desktop" / "openapi.json"
        if not ts_path.exists() or not openapi_path.exists():
            return
        from app.main import create_app

        current = create_app().openapi()
        committed = json.loads(openapi_path.read_text(encoding="utf-8"))
        assert set(current["paths"]) == set(committed["paths"]), (
            "openapi.json is stale; run scripts/tools/export_openapi.py"
        )
        schemas_now = set(current.get("components", {}).get("schemas", {}))
        schemas_old = set(committed.get("components", {}).get("schemas", {}))
        assert schemas_now == schemas_old, (
            f"schema drift: new={schemas_now - schemas_old} removed={schemas_old - schemas_now}"
        )


    h.check("openapi.json is up to date", openapi_typescript_is_current)

    print("== 3. settings schema ==")


    def settings_file_is_consistent() -> None:
        text = (ROOT / "apps" / "desktop" / "src" / "stores" / "settings.ts").read_text("utf-8")
        import re

        ids = re.findall(r'id: "([^"]+)"', text)
        assert len(ids) == len(set(ids)), "duplicate setting ids"
        for setting_id in ids:
            assert "." in setting_id, f"setting id without section prefix: {setting_id}"
        sections = set(re.findall(r'section: "([^"]+)"', text))
        labels = set(re.findall(r'^\s+(\w+): "', text, re.MULTILINE))
        missing = sections - labels
        assert not missing, f"sections without labels: {missing}"


    h.check("settings schema is internally consistent", settings_file_is_consistent)

    print("== 4. package manifests ==")


    def pyproject_deps_are_used() -> None:
        import re

        text = (ROOT / "backend" / "pyproject.toml").read_text("utf-8")
        deps = re.findall(r'"([a-zA-Z0-9_-]+)[><=]', text)
        assert "pillow" in deps or "Pillow" in deps
        assert "fonttools" in deps
        # Verify every declared runtime dependency is importable.
        import importlib

        mapping = {
            "fastapi": "fastapi",
            "uvicorn": "uvicorn",
            "pydantic": "pydantic",
            "fonttools": "fontTools",
            "pillow": "PIL",
        }
        for dep in deps:
            module = mapping.get(dep.lower())
            if module:
                importlib.import_module(module)


    h.check("declared dependencies import", pyproject_deps_are_used)


    def package_json_is_valid() -> None:
        data = json.loads((ROOT / "apps" / "desktop" / "package.json").read_text("utf-8"))
        assert data["scripts"]["build"]
        assert "react" in data["dependencies"]


    h.check("package.json is valid", package_json_is_valid)


    def tauri_config_is_valid() -> None:
        data = json.loads(
            (ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json").read_text("utf-8")
        )
        assert data["productName"] == "VectorForge"
        assert data["bundle"]["active"] is True
        icons = ROOT / "apps" / "desktop" / "src-tauri" / "icons"
        assert (icons / "icon.ico").exists(), "Windows icon missing"
        assert (icons / "icon.icns").exists(), "macOS icon missing"
        assert (icons / "32x32.png").exists(), "Linux icon missing"


    h.check("Tauri config and icons are complete", tauri_config_is_valid)

    print("== 5. documentation links ==")


    def docs_reference_existing_files() -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        import re

        links = re.findall(r"\]\(([^)#][^)]*)\)", readme)
        broken = []
        for link in links:
            if link.startswith(("http://", "https://", "mailto:")):
                continue
            target = link.split("#")[0]
            if target and not (ROOT / target).exists():
                broken.append(link)
        assert not broken, f"broken links in README: {broken}"


    h.check("README links resolve", docs_reference_existing_files)

    print("== 6. git hygiene ==")


    def gitignore_covers_outputs() -> None:
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in (
            "node_modules/",
            ".venv/",
            "target/",
            ".desloppify/",
            "testdata/exports/",
            "testdata/reconstructed/",
        ):
            assert entry in text, f"{entry} missing from .gitignore"


    h.check("build outputs are ignored", gitignore_covers_outputs)


    def no_secrets_committed() -> None:
        import subprocess

        result = subprocess.run(
            ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=False, timeout=60
        )
        files = result.stdout.splitlines()
        forbidden = [f for f in files if f.endswith((".env", ".pem", ".key")) or "id_rsa" in f]
        assert not forbidden, f"possible secret files tracked: {forbidden}"


    h.check("no secret files are tracked", no_secrets_committed)

    h.report()


if __name__ == "__main__":
    main()
