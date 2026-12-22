"""Testes property-based (Hypothesis) para invariantes financeiros e sanitização de imagens."""

from __future__ import annotations

import struct
from datetime import date, timedelta
from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from inquilino_certo.domain.atraso import calcular_atraso
from inquilino_certo.domain.models import IndexName, IndexSnapshot, Verdict
from inquilino_certo.domain.multa_rescisao import calcular_multa_rescisao
from inquilino_certo.domain.reajuste import calcular_reajuste
from inquilino_certo.infrastructure.image_sanitizer import (
    InvalidImageError,
    SanitizedImage,
    sanitize_image_bytes,
)


def _snapshot(rates: list[Decimal]) -> IndexSnapshot:
    months: dict[str, Decimal] = {}
    y, m = 2025, 1
    for rate in rates:
        months[f"{y:04d}-{m:02d}"] = rate
        if m == 12:
            y += 1
            m = 1
        else:
            m += 1
    return IndexSnapshot(
        version="hyp-v1",
        fonte="Sintético",
        coletado_em_utc="2026-12-21T00:00:00+00:00",
        sha256="0" * 64,
        series={IndexName.IPCA: months, IndexName.IGPM: months},
    )


def _make_jpeg_with_exif(exif_payload: bytes) -> bytes:
    seg_len = len(exif_payload) + 2
    app1 = b"\xff\xe1" + struct.pack(">H", seg_len) + exif_payload
    sos = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xaa\xbb\xff\xd9"
    return b"\xff\xd8" + app1 + sos


def _webp_chunk(chunk_id: bytes, payload: bytes) -> bytes:
    pad = b"\x00" if len(payload) % 2 == 1 else b""
    return chunk_id + struct.pack("<I", len(payload)) + payload + pad


def _make_webp_with_meta(exif_payload: bytes, xmp_payload: bytes) -> bytes:
    vp8x = _webp_chunk(b"VP8X", bytes([0x0C]) + b"\x00" * 9)
    exif = _webp_chunk(b"EXIF", exif_payload)
    xmp = _webp_chunk(b"XMP ", xmp_payload)
    vp8 = _webp_chunk(b"VP8 ", b"\x00\x01\x02\x03")
    body = vp8x + exif + xmp + vp8
    return b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP" + body


@settings(max_examples=60, deadline=None)
@given(
    aluguel=st.integers(min_value=1, max_value=50_000_000),
    rates=st.lists(
        st.decimals(min_value="-5.00", max_value="5.00", places=2, allow_nan=False),
        min_size=1,
        max_size=12,
    ),
    aplicar_deflacao=st.booleans(),
    delta=st.integers(min_value=-10_000, max_value=10_000),
)
def test_reajuste_invariants(
    aluguel: int,
    rates: list[Decimal],
    aplicar_deflacao: bool,
    delta: int,
) -> None:
    snap = _snapshot(rates)
    fim = f"2025-{len(rates):02d}"
    base = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=aluguel,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim=fim,
        valor_cobrado_cents=None,
        aplicar_deflacao=aplicar_deflacao,
    )
    assert isinstance(base.novo_aluguel_cents, int)
    assert base.novo_aluguel_cents >= 0
    if not aplicar_deflacao:
        assert base.novo_aluguel_cents >= aluguel

    cobrado = max(0, base.novo_aluguel_cents + delta)
    checked = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=aluguel,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim=fim,
        valor_cobrado_cents=cobrado,
        aplicar_deflacao=aplicar_deflacao,
    )
    if cobrado == base.novo_aluguel_cents:
        assert checked.veredito == Verdict.CONFERE
        assert checked.diferenca_cents == 0
    else:
        assert checked.veredito == Verdict.DIVERGE
        assert checked.diferenca_cents == cobrado - base.novo_aluguel_cents

    higher = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=aluguel + 100,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim=fim,
        valor_cobrado_cents=None,
        aplicar_deflacao=aplicar_deflacao,
    )
    assert isinstance(higher.novo_aluguel_cents, int)
    assert higher.novo_aluguel_cents >= base.novo_aluguel_cents


@settings(max_examples=60, deadline=None)
@given(
    aluguel=st.integers(min_value=1, max_value=10_000_000),
    multa_base=st.decimals(min_value="0", max_value="12", places=2, allow_nan=False),
    duracao_dias=st.integers(min_value=1, max_value=1800),
    offset_saida=st.integers(min_value=0, max_value=2000),
    isencao=st.booleans(),
)
def test_multa_rescisao_invariants(
    aluguel: int,
    multa_base: Decimal,
    duracao_dias: int,
    offset_saida: int,
    isencao: bool,
) -> None:
    inicio = date(2025, 1, 1)
    fim = inicio + timedelta(days=duracao_dias)
    saida = inicio + timedelta(days=offset_saida)
    res = calcular_multa_rescisao(
        aluguel_cents=aluguel,
        multa_base_alugueis=multa_base,
        data_inicio_contrato=inicio,
        data_fim_contrato=fim,
        data_saida=saida,
        valor_cobrado_cents=None,
        isencao_transferencia_emprego=isencao,
    )
    assert 0 <= res.multa_devida_cents <= res.multa_base_cents
    assert res.dias_cumpridos + res.dias_restantes == res.dias_totais
    if isencao or saida >= fim:
        assert res.multa_devida_cents == 0

    later = calcular_multa_rescisao(
        aluguel_cents=aluguel,
        multa_base_alugueis=multa_base,
        data_inicio_contrato=inicio,
        data_fim_contrato=fim,
        data_saida=saida + timedelta(days=1),
        valor_cobrado_cents=None,
        isencao_transferencia_emprego=isencao,
    )
    assert later.multa_devida_cents <= res.multa_devida_cents


@settings(max_examples=60, deadline=None)
@given(
    valor=st.integers(min_value=1, max_value=10_000_000),
    dias_offset=st.integers(min_value=-30, max_value=365),
    multa_pct=st.decimals(min_value="0", max_value="20", places=2, allow_nan=False),
    juros_pct=st.decimals(min_value="0", max_value="10", places=2, allow_nan=False),
)
def test_atraso_invariants(
    valor: int,
    dias_offset: int,
    multa_pct: Decimal,
    juros_pct: Decimal,
) -> None:
    venc = date(2025, 6, 10)
    pag = venc + timedelta(days=dias_offset)
    res = calcular_atraso(
        valor_original_cents=valor,
        data_vencimento=venc,
        data_pagamento=pag,
        multa_moratoria_percentual=multa_pct,
        juros_mensal_percentual=juros_pct,
        valor_cobrado_cents=None,
    )
    assert res.total_devido_cents is not None
    assert res.correcao_cents is not None
    assert res.total_devido_cents >= valor
    assert res.total_devido_cents == (
        valor + res.multa_moratoria_cents + res.juros_cents + res.correcao_cents
    )
    if pag <= venc:
        assert res.dias_atraso == 0
        assert res.multa_moratoria_cents == 0
        assert res.juros_cents == 0
        assert res.correcao_cents == 0


@settings(max_examples=60, deadline=None)
@given(raw=st.binary(min_size=0, max_size=2048))
def test_image_sanitizer_arbitrary_bytes_never_crash(raw: bytes) -> None:
    try:
        res = sanitize_image_bytes(raw)
        assert isinstance(res, SanitizedImage)
    except InvalidImageError:
        pass


@settings(max_examples=60, deadline=None)
@given(exif=st.binary(min_size=1, max_size=256))
def test_jpeg_exif_stripping_is_idempotent(exif: bytes) -> None:
    raw = _make_jpeg_with_exif(b"Exif\x00\x00" + exif)
    first = sanitize_image_bytes(raw)
    assert first.mime_type == "image/jpeg"
    assert first.metadata_bytes_removed > 0
    second = sanitize_image_bytes(first.data)
    assert second.data == first.data
    assert second.metadata_bytes_removed == 0


@settings(max_examples=60, deadline=None)
@given(
    exif=st.binary(min_size=1, max_size=128),
    xmp=st.binary(min_size=1, max_size=128),
)
def test_webp_exif_xmp_stripping_clears_vp8x_and_is_idempotent(exif: bytes, xmp: bytes) -> None:
    raw = _make_webp_with_meta(exif, xmp)
    first = sanitize_image_bytes(raw)
    assert first.mime_type == "image/webp"
    assert first.metadata_bytes_removed > 0
    assert b"EXIF" not in first.data
    assert b"XMP " not in first.data
    riff_declared = struct.unpack("<I", first.data[4:8])[0]
    assert riff_declared == len(first.data) - 8
    # VP8X começa em offset 12 (chunk id 4B + size 4B + flags 1B -> offset 20)
    assert first.data[12:16] == b"VP8X"
    flags = first.data[20]
    assert (flags & 0x08) == 0
    assert (flags & 0x04) == 0
    second = sanitize_image_bytes(first.data)
    assert second.data == first.data
    assert second.metadata_bytes_removed == 0
