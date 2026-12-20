from pathlib import Path

from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app


def _make_client(tmp_path: Path, env: str) -> TestClient:
    app = create_app(
        env=env,
        db_path=tmp_path / f"{env}.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        static_web_dir=tmp_path / "no_static",
    )
    return TestClient(app)


def test_docs_closed_in_production(tmp_path: Path) -> None:
    with _make_client(tmp_path, env="production") as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_extra_forbid_and_rfc9457(tmp_path: Path) -> None:
    with _make_client(tmp_path, env="local") as client:
        resp = client.post(
            "/api/v1/calculos/reajuste",
            json={
                "aluguel_atual_cents": 250000,
                "indice": "IPCA",
                "competencia_inicio": "2025-01",
                "competencia_fim": "2025-12",
                "campo_malicioso": "DROP TABLE simulations;",
            },
        )
        assert resp.status_code == 422
        assert resp.headers["content-type"].startswith("application/problem+json")
        body = resp.json()
        assert {"type", "title", "status", "detail", "instance"} <= set(body.keys())
        assert "Traceback" not in body["detail"]


def test_security_headers_present(tmp_path: Path) -> None:
    with _make_client(tmp_path, env="production") as client:
        resp = client.get("/health/live")
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.headers["X-Frame-Options"] == "DENY"
        assert resp.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_domain_value_error_returns_rfc9457_without_stacktrace(tmp_path: Path) -> None:
    with _make_client(tmp_path, env="local") as client:
        resp = client.post(
            "/api/v1/calculos/multa-rescisao",
            json={
                "aluguel_cents": 300000,
                "multa_base_alugueis": "3",
                "data_inicio_contrato": "2026-01-10",
                "data_fim_contrato": "2026-01-01",
                "data_saida": "2026-01-05",
            },
        )
        assert resp.status_code == 422
        assert resp.headers["content-type"].startswith("application/problem+json")
