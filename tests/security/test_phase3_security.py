import struct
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


def _jpeg(tag: bytes) -> bytes:
    exif = b"Exif\x00\x00GPS_PRIVATE_123"
    app1 = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    scan = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00" + tag + b"\xff\xd9"
    return b"\xff\xd8" + app1 + scan


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(
        env="local",
        db_path=tmp_path / "v.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )
    return TestClient(app)


def test_vistoria_short_circuit_identical_images(tmp_path: Path) -> None:
    img = _jpeg(b"SAME_PIXELS")
    with _make_client(tmp_path) as client:
        resp = client.post(
            "/api/v1/vistoria/comparar",
            data={"ambiente": "Sala", "observacao": "Pintura limpa"},
            files=[
                ("entrada", ("in.jpg", img, "image/jpeg")),
                ("saida", ("out.jpg", img, "image/jpeg")),
            ],
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["veredito"] == "Confere"
        assert body["itens"][0]["short_circuit"] is True
        assert body["itens"][0]["metadata_bytes_removed"] > 0
        assert "art. 23, III" in body["relatorio_markdown"]


def test_vistoria_different_images_uses_stub_and_strips_exif(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        resp = client.post(
            "/api/v1/vistoria/comparar",
            data={"ambiente": "Cozinha", "observacao": "Possível risco na bancada"},
            files=[
                ("entrada", ("in.jpg", _jpeg(b"PIXELS_A"), "image/jpeg")),
                ("saida", ("out.jpg", _jpeg(b"PIXELS_B"), "image/jpeg")),
            ],
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["provider_usado"] == "stub"
        assert body["itens"][0]["short_circuit"] is False
        assert body["itens"][0]["metadata_bytes_removed"] > 0
        assert "não substitui" in body["relatorio_markdown"]


def test_vistoria_rejects_fake_extension_and_svg(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        resp = client.post(
            "/api/v1/vistoria/comparar",
            data={"ambiente": "Banheiro"},
            files=[
                ("entrada", ("fake.jpg", b"<svg>xss</svg>", "image/jpeg")),
                ("saida", ("ok.jpg", _jpeg(b"PIXELS_B"), "image/jpeg")),
            ],
        )
        assert resp.status_code == 422


def test_vistoria_semaphore_saturation_returns_503_retry_after(tmp_path: Path) -> None:
    import asyncio

    with _make_client(tmp_path) as client:
        sem: asyncio.BoundedSemaphore = client.app.state.vistoria_semaphore  # type: ignore[attr-defined]
        # Esgota as vagas diretamente para validar proteção pré-body determinística
        while not sem.locked():
            sem._value -= 1

        resp = client.post(
            "/api/v1/vistoria/comparar",
            data={"ambiente": "Quarto"},
            files=[
                ("entrada", ("in.jpg", _jpeg(b"A"), "image/jpeg")),
                ("saida", ("out.jpg", _jpeg(b"B"), "image/jpeg")),
            ],
        )
        assert resp.status_code == 503
        assert resp.headers.get("retry-after") == "5"
        assert resp.headers["content-type"].startswith("application/problem+json")
