from pathlib import Path

from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app


def _make_client(tmp_path: Path, env: str = "local") -> TestClient:
    app = create_app(
        env=env,
        db_path=tmp_path / "test.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        static_web_dir=tmp_path / "no_static",
    )
    return TestClient(app)


def test_health_and_status_endpoints(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        assert client.get("/health/live").json() == {"status": "ok"}
        assert client.get("/health/ready").json() == {"status": "ready"}
        status = client.get("/status")
        assert status.status_code == 200
        assert status.json()["snapshot_version"] == "2026-11"
        assert "X-Request-ID" in status.headers


def test_indices_endpoint(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        resp = client.get("/api/v1/indices")
        assert resp.status_code == 200
        data = resp.json()
        assert data["version"] == "2026-11"
        assert len(data["sha256"]) == 64
        assert "IPCA" in data["series_disponiveis"]
        assert "IGP-M" in data["series_disponiveis"]


def test_reajuste_flow_and_idempotency(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        payload = {
            "aluguel_atual_cents": 250000,
            "indice": "IPCA",
            "competencia_inicio": "2025-01",
            "competencia_fim": "2025-12",
            "valor_cobrado_cents": None,
            "aplicar_deflacao": False,
        }
        r1 = client.post(
            "/api/v1/calculos/reajuste",
            json=payload,
            headers={"Idempotency-Key": "idem-reajuste-1"},
        )
        r2 = client.post(
            "/api/v1/calculos/reajuste",
            json=payload,
            headers={"Idempotency-Key": "idem-reajuste-1"},
        )
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r1.json()["simulacao_id"] == r2.json()["simulacao_id"]
        assert r1.json()["veredito"] == "Confere"
        assert len(r1.json()["memoria_mensal"]) == 12

        listed = client.get("/api/v1/simulacoes?limit=10").json()
        assert len(listed["items"]) == 1


def test_reajuste_missing_period_returns_dados_insuficientes(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        resp = client.post(
            "/api/v1/calculos/reajuste",
            json={
                "aluguel_atual_cents": 250000,
                "indice": "IPCA",
                "competencia_inicio": "2026-01",
                "competencia_fim": "2026-12",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["veredito"] == "Dados insuficientes"
        assert "2026-12" in data["competencias_ausentes"]


def test_multa_and_atraso_endpoints(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        m = client.post(
            "/api/v1/calculos/multa-rescisao",
            json={
                "aluguel_cents": 300000,
                "multa_base_alugueis": "3",
                "data_inicio_contrato": "2025-01-01",
                "data_fim_contrato": "2026-01-01",
                "data_saida": "2025-07-02",
                "isencao_transferencia_emprego": False,
            },
        )
        assert m.status_code == 200
        assert m.json()["multa_devida_cents"] == 451233

        a = client.post(
            "/api/v1/calculos/atraso",
            json={
                "valor_original_cents": 200000,
                "data_vencimento": "2026-05-10",
                "data_pagamento": "2026-05-25",
                "multa_moratoria_percentual": "10",
                "juros_mensal_percentual": "1",
                "valor_cobrado_cents": 221000,
            },
        )
        assert a.status_code == 200
        assert a.json()["total_devido_cents"] == 221000
        assert a.json()["veredito"] == "Confere"
