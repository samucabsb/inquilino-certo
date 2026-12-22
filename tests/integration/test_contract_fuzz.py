"""Fuzzing de contrato OpenAPI (Schemathesis) — estritamente com stub LLM offline."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import schemathesis
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, Phase, given, settings
from schemathesis.core.result import Ok

from inquilino_certo.api import auth_routes
from inquilino_certo.api.app import create_app
from inquilino_certo.infrastructure.ai_gateway import AIGatewayConfig


def _stub_cfg() -> AIGatewayConfig:
    return AIGatewayConfig(
        provider="stub",
        model="stub",
        env="local",
        ollama_base_url="http://127.0.0.1:11434",
        groq_api_key=None,
        allow_external_llm=False,
        zdr_confirmed=False,
        timeout_seconds=2.0,
        max_input_tokens=4000,
        max_output_tokens=700,
        daily_global_quota=10_000,
        kill_switch=False,
        mode="on",
    )


def _assert_no_500_and_rfc9457(resp: Any, op_label: str) -> None:
    assert resp.status_code < 500, f"HTTP {resp.status_code} em {op_label}: {resp.text[:300]}"
    if 400 <= resp.status_code < 500:
        ctype = resp.headers.get("content-type", "")
        assert "application/problem+json" in ctype, (
            f"4xx sem RFC 9457 em {op_label} (status={resp.status_code}, ctype={ctype})"
        )
        body = resp.json()
        assert isinstance(body, dict)
        assert {"title", "status", "detail"}.issubset(body.keys())
        assert "traceback" not in str(body).lower()


@pytest.fixture
def fuzz_app(tmp_path: Path) -> Any:
    auth_routes._auth_attempts.clear()
    app = create_app(
        env="local",
        db_path=tmp_path / "fuzz.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )
    with TestClient(app):
        yield app
    auth_routes._auth_attempts.clear()


def test_openapi_fuzzing_zero_500_and_rfc9457(fuzz_app: Any) -> None:
    schema = schemathesis.openapi.from_asgi("/openapi.json", fuzz_app)
    tested_ops = 0

    with TestClient(fuzz_app) as client:
        for result in schema.get_all_operations():
            if not isinstance(result, Ok):
                continue
            op = result.ok()
            if op.path in {"/metrics", "/api/v1/vistoria/comparar"}:
                continue
            tested_ops += 1
            op_label = f"{op.method.upper()} {op.path}"

            @settings(
                max_examples=8,
                deadline=None,
                phases=[Phase.generate],
                suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
            )
            @given(case=op.as_strategy())
            def _run(case: Any) -> None:
                # Mantém rate-limit de auth limpo durante fuzzing de payloads.
                auth_routes._auth_attempts.clear()
                resp = case.call(session=client)
                _assert_no_500_and_rfc9457(resp, op_label)  # noqa: B023

            _run()

    assert tested_ops >= 8, f"Esperava >= 8 operações fuzzadas, obteve {tested_ops}"
