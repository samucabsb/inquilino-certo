"""Extração segura de texto nativo de PDF (magic bytes %PDF-, limite de tamanho, em memória)."""

from __future__ import annotations

import io

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_PDF_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_EXTRACTED_CHARS = 50_000


class InvalidPdfError(ValueError):
    """Arquivo não é um PDF nativo válido ou excede os limites."""


def extract_text_from_pdf_bytes(data: bytes) -> str:
    if not data:
        raise InvalidPdfError("Arquivo PDF vazio.")
    if len(data) > MAX_PDF_BYTES:
        raise InvalidPdfError("Arquivo PDF excede o limite máximo de 5 MB.")
    if not data.startswith(b"%PDF-"):
        raise InvalidPdfError("Arquivo inválido: assinatura mágica %PDF- ausente.")

    try:
        reader = PdfReader(io.BytesIO(data))
        chunks: list[str] = []
        total = 0
        for page in reader.pages[:40]:
            page_text = page.extract_text() or ""
            if page_text:
                chunks.append(page_text)
                total += len(page_text)
                if total >= MAX_EXTRACTED_CHARS:
                    break
    except (PdfReadError, OSError, ValueError) as exc:
        raise InvalidPdfError("Não foi possível ler o texto deste PDF.") from exc

    text = "\n".join(chunks).strip()[:MAX_EXTRACTED_CHARS]
    if not text:
        raise InvalidPdfError(
            "PDF sem texto nativo selecionável (possível scan). "
            "OCR de PDFs escaneados não é suportado nesta versão; cole o texto manualmente."
        )
    return text
