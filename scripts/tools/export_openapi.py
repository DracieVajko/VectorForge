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


def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    temp.replace(target)

def main() -> None:
    output = ROOT / "apps" / "desktop" / "openapi.json"
    atomic_write_text(
        output,
        json.dumps(create_app().openapi(), indent=2, ensure_ascii=False),
    )
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
