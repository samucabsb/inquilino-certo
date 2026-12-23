"""Testes comportamentais do AI Gateway (Ollama/Groq HTTP mockado, cache LRU/TTL, breaker)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from inquilino_certo.infrastructure.ai_gateway import (
    AIGateway,
    AIGatewayConfig,
    AIGatewayError,
    ExternalLLMForbiddenError,
    PromptIntegrityError,
    load_verified_prompts,
)


def _cfg(**overrides: object) -> AIGatewayConfig:
    base: dict[str, object] = {
        "provider": "ollama",
        "model": "qwen2.5vl:3b",
        "env": "local",
        "ollama_base_url": "http://127.0.0.1:11434",
        "groq_api_key": None,
        "allow_external_llm": False,
        "zdr_confirmed": False,
        "timeout_seconds": 2.0,
        "max_input_tokens": 4000,
        "max_output_tokens": 700,
        "daily_global_quota": 100,
        "kill_switch": False,
        "vision_model": "qwen2.5vl:3b",
        "vision_timeout_seconds": 5.0,
        "mode": "on",
        "stub_delay_ms": 0,
    }
    base.update(overrides)
    return AIGatewayConfig(**base)  # type: ignore[arg-type]


def _json_response(status: int, payload: dict[str, object], url: str) -> httpx.Response:
    return httpx.Response(status, json=payload, request=httpx.Request("POST", url))


def test_ollama_complete_json_and_cache_hit() -> None:
    gw = AIGateway(_cfg())
    mock_post = AsyncMock(
        return_value=_json_response(
            200,
            {
                "message": {"content": '{"resumo":"ok","citacoes_ids":[]}'},
                "prompt_eval_count": 42,
                "eval_count": 12,
            },
            "http://127.0.0.1:11434/api/chat",
        )
    )
    with patch.object(gw, "_client", MagicMock(post=mock_post, aclose=AsyncMock())):
        r1 = asyncio.run(gw.complete_json(system_prompt="sys", prompt_sha="s1", user_payload="hi"))
        r2 = asyncio.run(gw.complete_json(system_prompt="sys", prompt_sha="s1", user_payload="hi"))
    assert r1.provider == "ollama" and r1.tokens_in == 42 and r1.tokens_out == 12
    assert r2.cached is True and r2.tokens_in == 0
    assert mock_post.await_count == 1


def test_groq_complete_json_and_missing_key() -> None:
    gw_nokey = AIGateway(
        _cfg(provider="groq", env="local", allow_external_llm=True, zdr_confirmed=True)
    )
    with pytest.raises(AIGatewayError, match="GROQ_API_KEY"):
        asyncio.run(gw_nokey.complete_json(system_prompt="s", prompt_sha="p", user_payload="u"))

    gw = AIGateway(
        _cfg(
            provider="groq",
            model="llama-3.1-8b-instant",
            env="production",
            groq_api_key="test-key-synthetic",
            allow_external_llm=True,
            zdr_confirmed=True,
        )
    )
    mock_post = AsyncMock(
        return_value=_json_response(
            200,
            {
                "choices": [{"message": {"content": '{"resumo":"groq-ok"}'}}],
                "usage": {"prompt_tokens": 15, "completion_tokens": 5},
            },
            "https://api.groq.com/openai/v1/chat/completions",
        )
    )
    with patch.object(gw, "_client", MagicMock(post=mock_post, aclose=AsyncMock())):
        res = asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="p", user_payload="u"))
    assert res.provider == "groq"
    assert res.tokens_in == 15 and res.tokens_out == 5
    assert "groq-ok" in res.content


def test_unsupported_provider_and_retry_on_503() -> None:
    gw_bad = AIGateway(_cfg(provider="desconhecido"))
    with pytest.raises(AIGatewayError, match="não suportado"):
        asyncio.run(gw_bad.complete_json(system_prompt="s", prompt_sha="p", user_payload="u"))

    gw = AIGateway(_cfg())
    mock_post = AsyncMock(
        side_effect=[
            _json_response(503, {"error": "busy"}, "http://127.0.0.1:11434/api/chat"),
            _json_response(
                200,
                {"message": {"content": '{"resumo":"retried"}'}, "prompt_eval_count": 10},
                "http://127.0.0.1:11434/api/chat",
            ),
        ]
    )
    with (
        patch.object(gw, "_client", MagicMock(post=mock_post, aclose=AsyncMock())),
        patch("inquilino_certo.infrastructure.ai_gateway.asyncio.sleep", new=AsyncMock()),
    ):
        res = asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="p", user_payload="retry"))
    assert "retried" in res.content
    assert mock_post.await_count == 2


def test_cache_ttl_lru_eviction_quota_and_kill_switch() -> None:
    gw_kill = AIGateway(_cfg(provider="stub", kill_switch=True))
    with pytest.raises(AIGatewayError):
        asyncio.run(gw_kill.complete_json(system_prompt="s", prompt_sha="p", user_payload="u"))

    gw_quota = AIGateway(_cfg(provider="stub", daily_global_quota=1))
    asyncio.run(gw_quota.complete_json(system_prompt="s", prompt_sha="p1", user_payload="u1"))
    with pytest.raises(AIGatewayError, match="Cota diária"):
        asyncio.run(gw_quota.complete_json(system_prompt="s", prompt_sha="p2", user_payload="u2"))

    gw = AIGateway(_cfg(provider="stub"))
    gw._cache_max_entries = 2
    gw._cache_ttl_seconds = 0.05
    asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="k1", user_payload="1"))
    asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="k2", user_payload="2"))
    asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="k3", user_payload="3"))
    assert len(gw._cache) == 2
    time.sleep(0.07)
    r_after_ttl = asyncio.run(
        gw.complete_json(system_prompt="s", prompt_sha="k3", user_payload="3")
    )
    assert r_after_ttl.cached is False


def test_circuit_breaker_opens_half_opens_and_recovers() -> None:
    gw = AIGateway(_cfg())
    gw._breaker_cooldown_seconds = 0.05
    fail_post = AsyncMock(side_effect=httpx.ConnectError("down"))
    with patch.object(gw, "_client", MagicMock(post=fail_post, aclose=AsyncMock())):
        for i in range(3):
            with pytest.raises(AIGatewayError):
                asyncio.run(
                    gw.complete_json(system_prompt="s", prompt_sha="p", user_payload=f"{i}")
                )
        with pytest.raises(AIGatewayError, match="circuit breaker"):
            asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="p", user_payload="blocked"))

    time.sleep(0.06)
    ok_post = AsyncMock(
        return_value=_json_response(
            200,
            {"message": {"content": '{"resumo":"recovered"}'}},
            "http://127.0.0.1:11434/api/chat",
        )
    )
    with patch.object(gw, "_client", MagicMock(post=ok_post, aclose=AsyncMock())):
        res = asyncio.run(gw.complete_json(system_prompt="s", prompt_sha="p", user_payload="probe"))
    assert "recovered" in res.content
    assert gw._consecutive_failures == 0


def test_compare_images_ollama_and_error_paths() -> None:
    gw_groq = AIGateway(
        _cfg(provider="groq", env="local", allow_external_llm=True, zdr_confirmed=True)
    )
    with pytest.raises(AIGatewayError, match="privacidade"):
        asyncio.run(
            gw_groq.compare_images_json(
                system_prompt="s",
                prompt_sha="p",
                ambiente="sala",
                observacao_usuario="",
                entrada_bytes=b"1",
                saida_bytes=b"2",
                entrada_sha256="a",
                saida_sha256="b",
            )
        )

    gw = AIGateway(_cfg())
    ok_post = AsyncMock(
        return_value=_json_response(
            200,
            {
                "message": {"content": '{"veredito":"Confere","classificacao":"sem_dano"}'},
                "prompt_eval_count": 50,
                "eval_count": 10,
            },
            "http://127.0.0.1:11434/api/chat",
        )
    )
    with patch.object(gw, "_client", MagicMock(post=ok_post, aclose=AsyncMock())):
        r1 = asyncio.run(
            gw.compare_images_json(
                system_prompt="s",
                prompt_sha="p",
                ambiente="sala",
                observacao_usuario="",
                entrada_bytes=b"1",
                saida_bytes=b"2",
                entrada_sha256="aa",
                saida_sha256="bb",
            )
        )
        r2 = asyncio.run(
            gw.compare_images_json(
                system_prompt="s",
                prompt_sha="p",
                ambiente="sala",
                observacao_usuario="",
                entrada_bytes=b"1",
                saida_bytes=b"2",
                entrada_sha256="aa",
                saida_sha256="bb",
            )
        )
    assert r1.provider == "ollama" and r2.cached is True

    fail_post = AsyncMock(side_effect=httpx.ReadTimeout("slow"))
    with (
        patch.object(gw, "_client", MagicMock(post=fail_post, aclose=AsyncMock())),
        pytest.raises(AIGatewayError, match="visão local"),
    ):
        asyncio.run(
            gw.compare_images_json(
                system_prompt="s",
                prompt_sha="p",
                ambiente="cozinha",
                observacao_usuario="",
                entrada_bytes=b"3",
                saida_bytes=b"4",
                entrada_sha256="cc",
                saida_sha256="dd",
            )
        )


def test_load_verified_prompts_failures(tmp_path: Path) -> None:
    with pytest.raises(PromptIntegrityError, match="não encontrado"):
        load_verified_prompts(tmp_path / "missing.json")

    manifest = tmp_path / "versao_congelada.json"
    manifest.write_text(
        json.dumps({"prompts": {"p": {"file": str(tmp_path / "p.md"), "sha256": "0" * 64}}}),
        encoding="utf-8",
    )
    with pytest.raises(PromptIntegrityError, match="ausente"):
        load_verified_prompts(manifest)

    p_file = tmp_path / "p.md"
    p_file.write_text("conteudo", encoding="utf-8")
    with pytest.raises(PromptIntegrityError, match="Hash SHA-256 inválido"):
        load_verified_prompts(manifest)

    valid_sha = hashlib.sha256(b"conteudo").hexdigest()
    manifest.write_text(
        json.dumps({"prompts": {"p": {"file": str(p_file), "sha256": valid_sha}}}),
        encoding="utf-8",
    )
    loaded = load_verified_prompts(manifest)
    assert loaded["p"][1] == valid_sha


@pytest.mark.parametrize("env", ["staging", "production"])
@pytest.mark.parametrize(
    ("model", "vision_model"),
    [
        ("llama3.2:3b", "qwen2.5vl:3b"),
        ("Qwen2.5VL:7b", "llava:7b"),
    ],
)
def test_qwen25vl_blocked_outside_local_with_ollama(
    env: str, model: str, vision_model: str
) -> None:
    with pytest.raises(ExternalLLMForbiddenError, match="não comercial"):
        AIGateway(_cfg(provider="ollama", env=env, model=model, vision_model=vision_model))


def test_qwen25vl_allowed_local_or_stub_and_other_ollama_model_allowed() -> None:
    gw_local = AIGateway(_cfg(provider="ollama", env="local", vision_model="qwen2.5vl:3b"))
    gw_stub = AIGateway(_cfg(provider="stub", env="production", vision_model="qwen2.5vl:3b"))
    gw_other = AIGateway(
        _cfg(provider="ollama", env="production", model="llama3.2:3b", vision_model="llava:7b")
    )
    assert gw_local.config.provider == "ollama"
    assert gw_stub.config.provider == "stub"
    assert gw_other.config.provider == "ollama"
