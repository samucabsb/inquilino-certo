"""Exporta o schema OpenAPI para openapi.json (sem subir servidor)."""

from __future__ import annotations

import json
from pathlib import Path

from inquilino_certo.api.app import create_app


def main() -> None:
    app = create_app(env="local")
    schema = app.openapi()
    output = Path("openapi.json")
    output.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Exported {output} ({output.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
