import json
import struct
import time
from decimal import Decimal
from pathlib import Path

from inquilino_certo.domain.contract_audit import (
    audit_contract_deterministic,
    extract_fields_deterministic,
)
from inquilino_certo.domain.models import IndexName, IndexSnapshot, Verdict
from inquilino_certo.domain.reajuste import calcular_reajuste
from inquilino_certo.infrastructure.ai_gateway import AIGateway, AIGatewayConfig
from inquilino_certo.infrastructure.image_sanitizer import sanitize_image_bytes
from inquilino_certo.infrastructure.legal_rag import load_legal_rag_index


def test_legal_corpus_uses_compiled_law_without_truncation_or_noise() -> None:
    corpus = json.loads(Path("data/legal_corpus.json").read_text(encoding="utf-8"))
    by_id = {a["id"]: a["texto"] for a in corpus["artigos"]}
    assert "l8245-art-4" in by_id
    assert "924" not in by_id["l8245-art-4"]
    assert "transferência" in by_id["l8245-art-4"].lower()
    assert "l8245-art-38" in by_id
    assert "três meses" in by_id["l8245-art-38"].lower()
    assert "[...]" not in by_id["l8245-art-22"]
    assert "[...]" not in by_id["l8245-art-23"]
    for art_id, texto in by_id.items():
        assert "SEÇÃO " not in texto, art_id
        assert "CAPÍTULO " not in texto, art_id


def test_rag_preserves_short_article_numbers() -> None:
    rag = load_legal_rag_index(Path("data/legal_corpus.json"))
    try:
        hits_4 = rag.search("art 4", top_k=3)
        assert hits_4 and hits_4[0].id == "l8245-art-4"
        hits_38 = rag.search("art 38", top_k=3)
        assert hits_38 and any(h.id == "l8245-art-38" for h in hits_38)
    finally:
        rag.close()


def test_audit_ignores_negated_prohibited_clauses() -> None:
    text = (
        "Cláusula 5: É vedada a vinculação ao salário mínimo ou dólar. "
        "Não será exigido fiador nem caução."
    )
    veredito, achados, _ = audit_contract_deterministic(
        aluguel_cents=250000,
        indice=IndexName.IPCA,
        multa_base_alugueis=Decimal("3"),
        prazo_meses=30,
        clausulas_texto=text,
    )
    assert veredito == Verdict.CONFERE
    temas = {a.tema for a in achados}
    assert "Indexação proibida" not in temas
    assert "Garantia locatícia" not in temas

    ext = extract_fields_deterministic(text)
    assert ext.clausulas_atencao == ()


def test_reajuste_observation_uses_ptbr_currency_format() -> None:
    snap = IndexSnapshot(
        version="2026-11",
        fonte="Teste",
        coletado_em_utc="2026-12-20T00:00:00Z",
        sha256="abc",
        series={IndexName.IPCA: {f"2025-{m:02d}": Decimal("0.50") for m in range(1, 13)}},
    )
    res = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=250000,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim="2025-12",
        valor_cobrado_cents=270000,
        aplicar_deflacao=True,
    )
    assert any("R$ 45,81" in obs for obs in res.observacoes)
    assert all("R$ 45.81" not in obs for obs in res.observacoes)


def test_webp_vp8x_clears_exif_and_xmp_flags() -> None:
    # VP8X chunk: flags byte with EXIF (0x08) | XMP (0x04) | ICC (0x20) = 0x2C
    vp8x_data = struct.pack("<B", 0x2C) + b"\x00" * 9
    vp8x = b"VP8X" + struct.pack("<I", len(vp8x_data)) + vp8x_data
    exif_data = b"GPS_SECRET_DATA!"
    exif = b"EXIF" + struct.pack("<I", len(exif_data)) + exif_data
    xmp_data = b"<xmp>SECRET</xmp>"
    xmp_pad = b"\x00" if len(xmp_data) % 2 else b""
    xmp = b"XMP " + struct.pack("<I", len(xmp_data)) + xmp_data + xmp_pad
    body = b"WEBP" + vp8x + exif + xmp
    raw = b"RIFF" + struct.pack("<I", len(body)) + body

    san = sanitize_image_bytes(raw)
    assert b"GPS_SECRET_DATA!" not in san.data
    assert b"SECRET" not in san.data
    # VP8X flags byte at offset 12 (after RIFF+size+WEBP) + 8 (chunk header) = index 20
    flags = san.data[20]
    assert (flags & 0x08) == 0  # EXIF bit cleared
    assert (flags & 0x04) == 0  # XMP bit cleared
    assert (flags & 0x20) == 0x20  # unrelated ICC bit preserved


def test_ai_gateway_cache_is_bounded_and_breaker_recovers() -> None:
    cfg = AIGatewayConfig(
        provider="stub",
        model="stub",
        env="local",
        ollama_base_url="http://127.0.0.1:11434",
        groq_api_key=None,
        allow_external_llm=False,
        zdr_confirmed=False,
        timeout_seconds=1.0,
        max_input_tokens=4000,
        max_output_tokens=700,
        daily_global_quota=100,
        kill_switch=False,
    )
    gw = AIGateway(cfg)
    assert hasattr(gw, "_cache_max_entries")
    assert hasattr(gw, "_cache_ttl_seconds")
    assert hasattr(gw, "_breaker_cooldown_seconds")
    # Simulate open breaker whose cooldown has already elapsed -> half-open allowed
    gw._consecutive_failures = 5
    gw._breaker_opened_at = time.monotonic() - 120.0
    gw._check_quota_and_circuit()  # must NOT raise after cooldown
