import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app
from inquilino_certo.infrastructure.ai_gateway import (
    AIGateway,
    AIGatewayConfig,
    AIGatewayError,
)


def _cfg(mode: str) -> AIGatewayConfig:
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
        daily_global_quota=100,
        kill_switch=False,
        mode=mode,
    )


def test_llm_mode_off_and_shadow() -> None:
    gw_off = AIGateway(_cfg("off"))
    with pytest.raises(AIGatewayError):
        asyncio.run(gw_off.complete_json(system_prompt="s", prompt_sha="abc", user_payload="hi"))

    gw_shadow = AIGateway(_cfg("shadow"))
    res = asyncio.run(
        gw_shadow.complete_json(system_prompt="s", prompt_sha="abc", user_payload="hi")
    )
    assert res.provider == "shadow:stub"
    assert res.content == "{}"


def test_csp_header_present(tmp_path: Path) -> None:
    app = create_app(
        env="production",
        db_path=tmp_path / "csp.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_cfg("on"),
    )
    with TestClient(app) as client:
        resp = client.get("/health/live")
        assert "Content-Security-Policy" in resp.headers
        assert "frame-ancestors 'none'" in resp.headers["Content-Security-Policy"]
        assert "default-src 'self'" in resp.headers["Content-Security-Policy"]
