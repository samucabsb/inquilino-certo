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
    with pytest.raises(AIGatewayError):
        asyncio.run(
            gw_off.compare_images_json(
                system_prompt="s",
                prompt_sha="abc",
                ambiente="sala",
                observacao_usuario="",
                entrada_bytes=b"1",
                saida_bytes=b"2",
                entrada_sha256="a",
                saida_sha256="b",
            )
        )

    gw_shadow = AIGateway(_cfg("shadow"))
    res = asyncio.run(
        gw_shadow.complete_json(system_prompt="s", prompt_sha="abc", user_payload="hi")
    )
    assert res.provider == "shadow:stub"
    assert res.content == "{}"

    res_img = asyncio.run(
        gw_shadow.compare_images_json(
            system_prompt="s",
            prompt_sha="abc",
            ambiente="sala",
            observacao_usuario="",
            entrada_bytes=b"1",
            saida_bytes=b"2",
            entrada_sha256="a",
            saida_sha256="b",
        )
    )
    assert res_img.provider == "shadow:stub"
    assert res_img.content == "{}"


def test_fly_client_ip_requires_explicit_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from inquilino_certo.api.auth_routes import _client_ip

    fake_req = SimpleNamespace(
        headers={"Fly-Client-IP": "203.0.113.10"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    monkeypatch.delenv("TRUST_FLY_CLIENT_IP", raising=False)
    assert _client_ip(fake_req) == "127.0.0.1"  # type: ignore[arg-type]

    monkeypatch.setenv("TRUST_FLY_CLIENT_IP", "true")
    assert _client_ip(fake_req) == "203.0.113.10"  # type: ignore[arg-type]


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


def test_stub_delay_exceeding_timeout_raises_gateway_error() -> None:
    cfg = AIGatewayConfig(
        provider="stub",
        model="stub",
        env="local",
        ollama_base_url="http://127.0.0.1:11434",
        groq_api_key=None,
        allow_external_llm=False,
        zdr_confirmed=False,
        timeout_seconds=0.05,
        max_input_tokens=4000,
        max_output_tokens=700,
        daily_global_quota=100,
        kill_switch=False,
        mode="on",
        stub_delay_ms=150,
    )
    gw = AIGateway(cfg)
    with pytest.raises(AIGatewayError, match="latência simulada"):
        asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="abc", user_payload="hi"))
