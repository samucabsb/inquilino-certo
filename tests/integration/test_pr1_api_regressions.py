import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app
from inquilino_certo.infrastructure.ai_gateway import AIGatewayConfig, GatewayResult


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


def _client(tmp_path: Path) -> TestClient:
    app = create_app(
        env="local",
        db_path=tmp_path / "pr1.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )
    return TestClient(app)


def test_hitl_extract_returns_full_redacted_text_not_1500_truncation(tmp_path: Path) -> None:
    tail = "Cláusula final importante com aluguel de R$ 2.000,00 e fiador e caução."
    long_text = ("A" * 2000) + " " + tail
    with _client(tmp_path) as client:
        resp = client.post("/api/v1/contratos/extrair", data={"texto": long_text})
        assert resp.status_code == 200
        body = resp.json()
        assert "texto_redigido" in body
        assert tail in body["texto_redigido"]


def test_idempotency_key_conflict_on_different_payload_and_user_scoping(tmp_path: Path) -> None:
    with _client(tmp_path) as c1, _client(tmp_path) as c2:
        p1 = {
            "aluguel_atual_cents": 250000,
            "indice": "IPCA",
            "competencia_inicio": "2025-01",
            "competencia_fim": "2025-12",
        }
        p2 = {
            "aluguel_atual_cents": 300000,
            "indice": "IPCA",
            "competencia_inicio": "2025-01",
            "competencia_fim": "2025-12",
        }
        r1 = c1.post("/api/v1/calculos/reajuste", json=p1, headers={"Idempotency-Key": "k-1"})
        assert r1.status_code == 200
        conflict = c1.post("/api/v1/calculos/reajuste", json=p2, headers={"Idempotency-Key": "k-1"})
        assert conflict.status_code == 409

        # Different authenticated user can reuse same Idempotency-Key cleanly
        c2.post(
            "/api/v1/auth/register",
            json={"email": "bob2@exemplo.com", "password": "Password123!"},
        )
        r_bob = c2.post("/api/v1/calculos/reajuste", json=p2, headers={"Idempotency-Key": "k-1"})
        assert r_bob.status_code == 200
        assert r_bob.json()["simulacao_id"] != r1.json()["simulacao_id"]


def test_simulacoes_cursor_pagination(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        for rent in (100000, 200000, 300000):
            client.post(
                "/api/v1/calculos/reajuste",
                json={
                    "aluguel_atual_cents": rent,
                    "indice": "IPCA",
                    "competencia_inicio": "2025-01",
                    "competencia_fim": "2025-12",
                },
            )
        page1 = client.get("/api/v1/simulacoes?limit=2").json()
        assert len(page1["items"]) == 2
        assert page1.get("next_cursor") is not None
        page2 = client.get(f"/api/v1/simulacoes?limit=2&cursor={page1['next_cursor']}").json()
        assert len(page2["items"]) == 1
        assert page2["items"][0]["id"] not in {i["id"] for i in page1["items"]}


def test_metrics_uses_route_template_not_raw_path(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        client.get("/rota-inexistente-999999")
        metrics_text = client.get("/metrics").text
        assert "rota-inexistente-999999" not in metrics_text


def test_vistoria_rejects_oversized_content_length_before_parsing(tmp_path: Path) -> None:
    with _client(tmp_path) as client:
        resp = client.post(
            "/api/v1/vistoria/comparar",
            content=b"tiny",
            headers={
                "Content-Type": "multipart/form-data; boundary=abc",
                "Content-Length": str(50 * 1024 * 1024),
            },
        )
        assert resp.status_code == 413


def test_audit_filters_hallucinated_citacao_ids(tmp_path: Path) -> None:
    app = create_app(
        env="local",
        db_path=tmp_path / "cit.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )

    class FakeGateway:
        async def complete_json(self, **_: object) -> GatewayResult:
            await asyncio.sleep(0)
            return GatewayResult(
                content=(
                    '{"resumo":"Teste","pontos_verificados":[],'
                    '"citacoes_ids":["l8245-art-4","art-inventado-999"]}'
                ),
                provider="fake",
                cached=False,
                tokens_in=1,
                tokens_out=1,
            )

        async def aclose(self) -> None:
            return None

    with TestClient(app) as client:
        app.state.ai_gateway = FakeGateway()
        resp = client.post(
            "/api/v1/contratos/auditar",
            json={
                "confirmado_pelo_usuario": True,
                "aluguel_cents": 250000,
                "indice": "IPCA",
                "multa_base_alugueis": "3",
                "prazo_meses": 30,
                "clausulas_texto": "Multa proporcional rescisão.",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "art-inventado-999" not in body.get("citacoes_validadas_ids", [])
        assert "l8245-art-4" in body.get("citacoes_validadas_ids", [])
