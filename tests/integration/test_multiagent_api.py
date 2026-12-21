"""Testes de integração do endpoint multiagente e prompt redator_minuta."""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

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
        daily_global_quota=100,
        kill_switch=False,
    )


def test_multiagent_audit_api_trace_draft_and_prompt_prefix(tmp_path: Path) -> None:
    app = create_app(
        env="local",
        db_path=tmp_path / "ma.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )
    with TestClient(app) as client:
        assert "redator_minuta" in app.state.prompts
        draft_prompt, draft_sha = app.state.prompts["redator_minuta"]
        assert len(draft_sha) == 64
        # Prefixo estático não deve conter timestamp/data dinâmica
        assert re.search(r"\b20\d{2}-\d{2}-\d{2}\b", draft_prompt) is None

        div = client.post(
            "/api/v1/contratos/auditar",
            json={
                "confirmado_pelo_usuario": True,
                "aluguel_cents": 250000,
                "indice": "IPCA",
                "multa_base_alugueis": "6",
                "prazo_meses": 30,
                "clausulas_texto": "CPF 123.456.789-00. Exige-se caução de 5 aluguéis.",
            },
        )
        assert div.status_code == 200
        body = div.json()
        assert body["veredito"] == "Diverge"
        assert len(body["steps"]) >= 4
        assert body["triagem_risco"] is not None
        assert body["minuta_notificacao"] is not None
        assert body["citacoes_bloqueadas"] == 0
        assert "123.456.789-00" not in json.dumps(body["steps"], ensure_ascii=False)

        conf = client.post(
            "/api/v1/contratos/auditar",
            json={
                "confirmado_pelo_usuario": True,
                "aluguel_cents": 250000,
                "indice": "IPCA",
                "multa_base_alugueis": "3",
                "prazo_meses": 30,
                "clausulas_texto": "Contrato residencial padrão com reajuste anual pelo IPCA.",
            },
        )
        assert conf.status_code == 200
        assert conf.json()["veredito"] == "Confere"
        assert conf.json()["minuta_notificacao"] is None
