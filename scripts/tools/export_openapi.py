"""Export the sidecar OpenAPI schema for TypeScript client generation.

Usage (from the project root):
    backend/.venv/Scripts/python scripts/tools/export_openapi.py
    cd apps/desktop
    npx openapi-typescript openapi.json -o src/services/api-types.ts
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from app.main import create_app


def main() -> None:
    output = ROOT / "apps" / "desktop" / "openapi.json"
    output.write_text(
        json.dumps(create_app().openapi(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
