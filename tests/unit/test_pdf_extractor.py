"""Testes unitários do extrator seguro de PDF nativo (infrastructure/pdf_extractor.py)."""

from __future__ import annotations

import io

import pytest
from pypdf import PdfWriter

from inquilino_certo.infrastructure.pdf_extractor import (
    MAX_PDF_BYTES,
    InvalidPdfError,
    extract_text_from_pdf_bytes,
)


def _minimal_text_pdf(text: str) -> bytes:
    """Gera PDF nativo mínimo válido em memória contendo o texto informado."""
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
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
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)


def _blank_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def test_pdf_rejects_empty_oversize_missing_magic_and_corrupt() -> None:
    with pytest.raises(InvalidPdfError, match="vazio"):
        extract_text_from_pdf_bytes(b"")

    with pytest.raises(InvalidPdfError, match="5 MB"):
        extract_text_from_pdf_bytes(b"%PDF-" + b"0" * MAX_PDF_BYTES)

    with pytest.raises(InvalidPdfError, match="%PDF-"):
        extract_text_from_pdf_bytes(b"not a pdf at all")

    with pytest.raises(InvalidPdfError, match="Não foi possível ler"):
        extract_text_from_pdf_bytes(b"%PDF-1.4\ngarbage-corrupt-content")


def test_pdf_extracts_native_text_and_rejects_blank_scan() -> None:
    raw = _minimal_text_pdf("Aluguel mensal R$ 2500,00 prazo 30 meses")
    extracted = extract_text_from_pdf_bytes(raw)
    assert "Aluguel mensal" in extracted
    assert "2500,00" in extracted

    with pytest.raises(InvalidPdfError, match="sem texto nativo"):
        extract_text_from_pdf_bytes(_blank_pdf())
