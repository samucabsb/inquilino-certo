from pathlib import Path

from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app
from inquilino_certo.infrastructure.ai_gateway import AIGatewayConfig


def _stub_config() -> AIGatewayConfig:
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


def _client(tmp_path: Path) -> TestClient:
    app = create_app(
        env="local",
        db_path=tmp_path / "phase2.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_config(),
    )
    return TestClient(app)


def test_rag_search_and_missing_topic(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        ok = client.get("/api/v1/rag/buscar?q=multa+rescisao")
        assert ok.status_code == 200
        assert ok.json()["veredito"] == "Confere"
        assert len(ok.json()["resultados"]) >= 1

        miss = client.get("/api/v1/rag/buscar?q=xyznonexistentterm")
        assert miss.status_code == 200
        assert miss.json()["veredito"] == "Dados insuficientes"
        assert miss.json()["resultados"] == []


def test_extract_hitl_and_audit_flow(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        ext = client.post(
            "/api/v1/contratos/extrair",
            data={
                "texto": (
                    "Aluguel de R$ 2.400,00 pelo IGP-M, multa de 3 aluguéis, "
                    "prazo de 30 meses. CPF 123.456.789-00."
                )
            },
        )
        assert ext.status_code == 200
        data = ext.json()
        assert data["exige_confirmacao_humana"] is True
        assert data["aluguel_cents"] == 240000
        assert data["pii_mascarados"] >= 1
        assert "123.456.789-00" not in data["texto_redigido_preview"]

        # Sem confirmação HITL -> bloqueado
        denied = client.post(
            "/api/v1/contratos/auditar",
            json={"confirmado_pelo_usuario": False, "aluguel_cents": 240000, "prazo_meses": 30},
        )
        assert denied.status_code == 422

        # Com confirmação HITL -> retorna parecer stub + artigos verificáveis
        audit = client.post(
            "/api/v1/contratos/auditar",
            json={
                "confirmado_pelo_usuario": True,
                "aluguel_cents": 240000,
                "indice": "IGP-M",
                "multa_base_alugueis": "3",
                "prazo_meses": 30,
                "clausulas_texto": "Fiador e caução simultâneos.",
            },
        )
        assert audit.status_code == 200
        body = audit.json()
        assert body["veredito"] == "Diverge"
        assert body["provider_usado"] == "stub"
        assert len(body["evidencias_legais"]) >= 1

        # Métricas Prometheus expostas
        metrics = client.get("/metrics")
        assert metrics.status_code == 200
        assert "inquilino_http_requests_total" in metrics.text
        assert "inquilino_ai_tokens_total" in metrics.text
