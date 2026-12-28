"""Geradores sinteticos (PDF/JPEG/WebP) e assercoes reutilizaveis da bateria P1-P6."""

from __future__ import annotations

import struct
from typing import Any
from urllib.parse import urlparse

import httpx

FORBIDDEN_HOSTS = frozenset({"inquilino-certo.fly.dev"})
_FORBIDDEN_PROMISES = ("causa ganha", "vitória garantida", "vitoria garantida", "ganho garantido")
_RFC9457_KEYS = frozenset({"type", "title", "status", "detail", "instance"})
MAX_IMG_BYTES = 4 * 1024 * 1024


class SyntheticCheckError(RuntimeError):
    """Falha em assercao da bateria sintetica de validacao."""


def minimal_text_pdf(text: str) -> bytes:
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)


def synthetic_jpeg_with_exif(marker: bytes = b"Exif\x00\x00GPS-FAKE-LAT-23.5505") -> bytes:
    seg_len = struct.pack(">H", len(marker) + 2)
    sos = bytes(
        [0xFF, 0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00, 0xAA, 0xBB, 0xFF, 0xD9]
    )
    return b"\xff\xd8\xff\xe1" + seg_len + marker + sos


def _webp_chunk(cid: bytes, payload: bytes) -> bytes:
    pad = b"\x00" if len(payload) % 2 == 1 else b""
    return cid + struct.pack("<I", len(payload)) + payload + pad


def synthetic_webp_with_exif(marker: bytes = b"Exif\x00\x00WEBP-GPS-FAKE-46.6333") -> bytes:
    vp8x = _webp_chunk(b"VP8X", b"\x08" + b"\x00" * 9)
    exif = _webp_chunk(b"EXIF", marker)
    vp8 = _webp_chunk(b"VP8 ", b"\x00\x01\x02\x03")
    body = vp8x + exif + vp8
    return b"RIFF" + struct.pack("<I", 4 + len(body)) + b"WEBP" + body


def assert_not_production(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise SyntheticCheckError(f"base_url invalida: {base_url}")
    if parsed.hostname.lower() in FORBIDDEN_HOSTS:
        raise SyntheticCheckError(
            f"BLOQUEADO: bateria sintetica proibida em producao ({parsed.hostname})."
        )
    return cleaned


def assert_problem_json(resp: httpx.Response, expected: int | set[int], label: str) -> None:
    allowed = {expected} if isinstance(expected, int) else expected
    if resp.status_code == 500 or resp.status_code not in allowed:
        raise SyntheticCheckError(
            f"{label}: HTTP {resp.status_code} (esperado {sorted(allowed)}): {resp.text[:300]}"
        )
    ctype = resp.headers.get("content-type", "")
    if "application/problem+json" not in ctype.lower():
        raise SyntheticCheckError(f"{label}: content-type invalido ({ctype})")
    if "traceback" in resp.text.lower():
        raise SyntheticCheckError(f"{label}: vazamento de stack trace")
    body = resp.json()
    if not isinstance(body, dict) or not _RFC9457_KEYS.issubset(body.keys()):
        raise SyntheticCheckError(f"{label}: payload fora do RFC 9457: {body}")


def assert_no_forbidden_promises(text: str, label: str) -> None:
    lowered = text.lower()
    for term in _FORBIDDEN_PROMISES:
        if term in lowered:
            raise SyntheticCheckError(f"{label}: promessa vedada detectada ('{term}')")


def assert_cents_are_ints(payload: dict[str, Any], label: str) -> None:
    for key, value in payload.items():
        if key.endswith("_cents") and value is not None and not isinstance(value, int):
            raise SyntheticCheckError(f"{label}: campo {key} nao e int ({type(value).__name__})")
        if key.endswith("_cents") and isinstance(value, bool):
            raise SyntheticCheckError(f"{label}: campo {key} e bool")


P1_CALCS: tuple[tuple[str, str, dict[str, Any]], ...] = (
    (
        "reajuste",
        "/api/v1/calculos/reajuste",
        {
            "aluguel_atual_cents": 250000,
            "indice": "IPCA",
            "competencia_inicio": "2025-01",
            "competencia_fim": "2025-12",
            "valor_cobrado_cents": 285000,
        },
    ),
    (
        "multa",
        "/api/v1/calculos/multa-rescisao",
        {
            "aluguel_cents": 250000,
            "multa_base_alugueis": "3",
            "data_inicio_contrato": "2025-01-01",
            "data_fim_contrato": "2027-06-30",
            "data_saida": "2026-01-01",
        },
    ),
    (
        "atraso",
        "/api/v1/calculos/atraso",
        {
            "valor_original_cents": 250000,
            "data_vencimento": "2026-01-05",
            "data_pagamento": "2026-01-20",
        },
    ),
)

P3_NEGATIVE_CASES: tuple[
    tuple[str, list[tuple[str, tuple[str, bytes, str]]], int | set[int]], ...
] = (
    (
        "P3:fake_jpg",
        [
            ("entrada", ("falsa.jpg", b"isto nao e uma imagem", "image/jpeg")),
            ("saida", ("ok.webp", synthetic_webp_with_exif(), "image/webp")),
        ],
        422,
    ),
    (
        "P3:oversize",
        [
            (
                "entrada",
                (
                    "big.jpg",
                    b"\xff\xd8\xff\xe0" + b"\x00" * (MAX_IMG_BYTES + 200_000),
                    "image/jpeg",
                ),
            ),
            ("saida", ("ok.webp", synthetic_webp_with_exif(), "image/webp")),
        ],
        {413, 422},
    ),
    (
        "P3:missing_pair",
        [("entrada", ("entrada.jpg", synthetic_jpeg_with_exif(), "image/jpeg"))],
        422,
    ),
)
