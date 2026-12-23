"""Testes unitários do script de smoke pós-deploy (scripts/smoke_deploy.py)."""

from __future__ import annotations

import importlib.util
import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "smoke_deploy", Path(__file__).resolve().parents[2] / "scripts" / "smoke_deploy.py"
)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)
SmokeCheckError = _MOD.SmokeCheckError
run_smoke = _MOD.run_smoke


@contextmanager
def _fake_server(
    *,
    commit_sha: str = "abc123",
    env: str = "production",
    docs_status: int = 404,
) -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def _send_json(self, code: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/health/ready":
                self._send_json(200, {"status": "ready"})
            elif self.path == "/status":
                self._send_json(200, {"status": "ok", "env": env, "commit_sha": commit_sha})
            elif self.path.startswith("/api/v1/rag/buscar"):
                self._send_json(200, {"veredito": "Confere", "resultados": [{"id": "l8245-art-4"}]})
            elif self.path == "/docs":
                self._send_json(docs_status, {"detail": "docs"})
            else:
                self._send_json(404, {"detail": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            if self.path == "/api/v1/calculos/reajuste":
                self._send_json(200, {"veredito": "Confere"})
            else:
                self._send_json(404, {"detail": "not found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_smoke_deploy_happy_path() -> None:
    with _fake_server(commit_sha="deadbeef", env="production", docs_status=404) as base_url:
        result = run_smoke(
            base_url=base_url,
            expected_sha="deadbeef",
            expected_env="production",
            timeout_s=5.0,
            poll_interval_s=0.05,
        )
    assert result["commit_sha"] == "deadbeef"
    assert result["env"] == "production"


def test_smoke_deploy_fails_on_wrong_sha() -> None:
    with (
        _fake_server(commit_sha="oldsha", env="production", docs_status=404) as base_url,
        pytest.raises(SmokeCheckError, match="commit_sha"),
    ):
        run_smoke(
            base_url=base_url,
            expected_sha="newsha",
            expected_env="production",
            timeout_s=5.0,
            poll_interval_s=0.05,
        )


def test_smoke_deploy_fails_if_docs_exposed_in_production() -> None:
    with (
        _fake_server(commit_sha="abc123", env="production", docs_status=200) as base_url,
        pytest.raises(SmokeCheckError, match="/docs"),
    ):
        run_smoke(
            base_url=base_url,
            expected_sha="abc123",
            expected_env="production",
            timeout_s=5.0,
            poll_interval_s=0.05,
        )
