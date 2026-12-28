"""Testes de regressão TDD (RED -> GREEN) para os achados reais do relatório Goldfish."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from pathlib import Path

from inquilino_certo.api.app import create_app
from inquilino_certo.application.audit_graph import AuditGraphInput, run_audit_graph
from inquilino_certo.domain.models import IndexName
from inquilino_certo.infrastructure.ai_gateway import AIGateway, AIGatewayConfig
from inquilino_certo.infrastructure.embeddings import HashNgramEmbedder
from inquilino_certo.infrastructure.legal_rag import load_legal_rag_index


def _stub_gateway() -> AIGateway:
    return AIGateway(
        AIGatewayConfig(
            provider="stub",
            model="stub-model",
            env="production",
            ollama_base_url="http://127.0.0.1:11434",
            groq_api_key=None,
            allow_external_llm=False,
            zdr_confirmed=False,
            timeout_seconds=2.0,
            max_input_tokens=4000,
            max_output_tokens=700,
            daily_global_quota=100,
            kill_switch=False,
            vision_model="qwen2.5vl:3b",
            vision_timeout_seconds=5.0,
            mode="on",
            stub_delay_ms=0,
        )
    )


def test_vistoria_openapi_declares_multipart_request_body(tmp_path: Path) -> None:
    app = create_app(
        env="local",
        db_path=tmp_path / "oa.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        static_web_dir=tmp_path / "no_static",
    )
    schema = app.openapi()
    post_op = schema["paths"]["/api/v1/vistoria/comparar"]["post"]
    req_body = post_op["requestBody"]
    assert req_body["required"] is True
    mp_schema = req_body["content"]["multipart/form-data"]["schema"]
    props = mp_schema["properties"]
    assert set(mp_schema["required"]) == {"entrada", "saida"}
    for field in ("entrada", "saida", "ambiente", "observacao"):
        assert field in props


def test_vistoria_stub_message_hides_dev_and_noncommercial_model() -> None:
    gw = _stub_gateway()
    try:
        res = asyncio.run(
            gw.compare_images_json(
                system_prompt="sys",
                prompt_sha="sha",
                ambiente="Sala",
                observacao_usuario="",
                entrada_bytes=b"1",
                saida_bytes=b"2",
                entrada_sha256="aa",
                saida_sha256="bb",
            )
        )
        desc = str(json.loads(res.content)["descricao"]).lower()
    finally:
        asyncio.run(gw.aclose())
    assert "qwen2.5vl" not in desc
    assert "ollama" not in desc
    assert "stub" not in desc


def test_audit_graph_neutral_trace_and_no_condo_leak() -> None:
    rag = load_legal_rag_index(Path("data/legal_corpus.json"), embedder=HashNgramEmbedder())
    gw = _stub_gateway()
    try:
        out = asyncio.run(
            run_audit_graph(
                inp=AuditGraphInput(
                    aluguel_cents=250000,
                    indice=IndexName.IPCA,
                    multa_base_alugueis=Decimal("6"),
                    prazo_meses=30,
                    clausulas_texto="Exige-se caução de 5 aluguéis e fiador solidário.",
                ),
                rag=rag,
                gateway=gw,
                sys_prompt="sys",
                prompt_sha="sha1",
                draft_prompt="draft",
                draft_prompt_sha="sha2",
            )
        )
    finally:
        asyncio.run(gw.aclose())
        rag.close()

    assert all("neut=False" not in s.nota for s in out.steps)
    val_step = next(s for s in out.steps if s.agente == "validador_neutralidade")
    assert "filtro_neutralidade=ok" in val_step.nota
    assert "cc-art-1333" not in {e.id for e in out.evidencias}
