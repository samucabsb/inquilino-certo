"""Teste de sobrevivência a restart/redeploy (SQLite WAL + cookies Secure em produção)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app


def _make_prod_client(db_path: Path, static_dir: Path) -> TestClient:
    app = create_app(
        env="production",
        db_path=db_path,
        snapshot_path=Path("data/indices_snapshot.json"),
        static_web_dir=static_dir,
    )
    return TestClient(app, base_url="https://inquilino-certo.fly.dev")


def test_sqlite_wal_persistence_and_idempotency_across_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "inquilino_certo.db"
    no_static = tmp_path / "no_static"
    reajuste_payload = {
        "aluguel_atual_cents": 250000,
        "indice": "IPCA",
        "competencia_inicio": "2025-01",
        "competencia_fim": "2025-12",
        "valor_cobrado_cents": None,
        "aplicar_deflacao": False,
    }

    with _make_prod_client(db_path, no_static) as client1:
        assert client1.get("/docs").status_code == 404
        assert client1.get("/redoc").status_code == 404
        assert client1.get("/openapi.json").status_code == 404

        reg = client1.post(
            "/api/v1/auth/register",
            json={"email": "restart@exemplo.com", "password": "SenhaForteRestart123!"},
        )
        assert reg.status_code == 201

        created = client1.post(
            "/api/v1/calculos/reajuste",
            json=reajuste_payload,
            headers={"Idempotency-Key": "restart-idem-1"},
        )
        assert created.status_code == 200
        simulacao_id = created.json()["simulacao_id"]
        assert created.json()["veredito"] == "Confere"

    # Simula redeploy/restart: nova instância FastAPI apontando para o mesmo volume /data.
    with _make_prod_client(db_path, no_static) as client2:
        login = client2.post(
            "/api/v1/auth/login",
            json={"email": "restart@exemplo.com", "password": "SenhaForteRestart123!"},
        )
        assert login.status_code == 200

        listed = client2.get("/api/v1/simulacoes?limit=10")
        assert listed.status_code == 200
        ids = [item["id"] for item in listed.json()["items"]]
        assert simulacao_id in ids

        replay = client2.post(
            "/api/v1/calculos/reajuste",
            json=reajuste_payload,
            headers={"Idempotency-Key": "restart-idem-1"},
        )
        assert replay.status_code == 200
        assert replay.json()["simulacao_id"] == simulacao_id

        conflict = client2.post(
            "/api/v1/calculos/reajuste",
            json={**reajuste_payload, "aluguel_atual_cents": 300000},
            headers={"Idempotency-Key": "restart-idem-1"},
        )
        assert conflict.status_code == 409
        assert conflict.headers["content-type"].startswith("application/problem+json")
