"""Validação de magic bytes e remoção de EXIF/GPS/XMP em nível de bytes (stdlib puro).

Zero dependência de Pillow/libvips para reduzir superfície de ataque de codecs C.
"""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass

MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MB por imagem
_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_PNG_STRIP_CHUNKS = {b"eXIf", b"tEXt", b"iTXt", b"zTXt"}
_WEBP_STRIP_CHUNKS = {b"EXIF", b"XMP "}


class InvalidImageError(ValueError):
    """Imagem inválida, formato não suportado ou acima do limite."""


@dataclass(frozen=True, slots=True)
class SanitizedImage:
    mime_type: str
    data: bytes
    sha256: str
    metadata_bytes_removed: int


def _strip_jpeg(data: bytes) -> tuple[bytes, int]:
    """Remove segmentos APP1-APP15 (0xFFE1-0xFFEF: Exif/GPS/XMP/IPTC) e COM (0xFFFE)."""
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        raise InvalidImageError("JPEG inválido.")

    out = bytearray(data[:2])
    pos = 2
    removed = 0
    length = len(data)

    while pos < length:
        if data[pos] != 0xFF:
            out.extend(data[pos:])
            break
        while pos < length and data[pos] == 0xFF:
            pos += 1
        if pos >= length:
            break
        marker = data[pos]
        pos += 1

        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7) or marker == 0x01:
            out.extend((0xFF, marker))
            if marker == 0xD9:
                break
            continue

        if marker == 0xDA:  # Start of Scan — copia o resto bruto (pixels)
            out.extend((0xFF, marker))
            out.extend(data[pos:])
            break

        if pos + 2 > length:
            raise InvalidImageError("Segmento JPEG truncado.")
        seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > length:
            raise InvalidImageError("Comprimento de segmento JPEG inválido.")

        if (0xE1 <= marker <= 0xEF) or marker == 0xFE:
            removed += 2 + seg_len
        else:
            out.extend((0xFF, marker))
            out.extend(data[pos : pos + seg_len])
        pos += seg_len

    return bytes(out), removed


def _strip_png(data: bytes) -> tuple[bytes, int]:
    """Remove chunks de metadados (eXIf, tEXt, iTXt, zTXt) preservando imagem."""
    if not data.startswith(_PNG_SIG):
        raise InvalidImageError("PNG inválido.")

    out = bytearray(_PNG_SIG)
    pos = len(_PNG_SIG)
    removed = 0
    length = len(data)

    while pos + 8 <= length:
        chunk_len = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        total_len = 12 + chunk_len
        if pos + total_len > length:
            raise InvalidImageError("Chunk PNG truncado.")

        if chunk_type in _PNG_STRIP_CHUNKS:
            removed += total_len
        else:
            out.extend(data[pos : pos + total_len])
        pos += total_len
        if chunk_type == b"IEND":
            break

    return bytes(out), removed


def _strip_webp(data: bytes) -> tuple[bytes, int]:
    """Remove chunks EXIF e XMP de containers RIFF/WEBP e limpa flags VP8X."""
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise InvalidImageError("WebP inválido.")

    body = bytearray()
    pos = 12
    removed = 0
    stripped_exif = False
    stripped_xmp = False
    vp8x_offset: int | None = None
    length = len(data)

    while pos + 8 <= length:
        chunk_id = data[pos : pos + 4]
        chunk_size = struct.unpack("<I", data[pos + 4 : pos + 8])[0]
        padded_size = chunk_size + (chunk_size & 1)
        total_len = 8 + padded_size
        if pos + total_len > length:
            raise InvalidImageError("Chunk WebP truncado.")

        if chunk_id in _WEBP_STRIP_CHUNKS:
            removed += total_len
            if chunk_id == b"EXIF":
                stripped_exif = True
            elif chunk_id == b"XMP ":
                stripped_xmp = True
        else:
            if chunk_id == b"VP8X" and chunk_size >= 1:
                vp8x_offset = len(body) + 8
            body.extend(data[pos : pos + total_len])
        pos += total_len

    if vp8x_offset is not None and (stripped_exif or stripped_xmp):
        flags = body[vp8x_offset]
        if stripped_exif:
            flags &= ~0x08  # clear EXIF bit
        if stripped_xmp:
            flags &= ~0x04  # clear XMP bit
        body[vp8x_offset] = flags

    riff_size = struct.pack("<I", 4 + len(body))
    return b"RIFF" + riff_size + b"WEBP" + bytes(body), removed


def sanitize_image_bytes(data: bytes) -> SanitizedImage:
    """Valida magic bytes reais, impõe limite de 4 MB e remove metadados sensíveis."""
    if not data:
        raise InvalidImageError("Imagem vazia.")
    if len(data) > MAX_IMAGE_BYTES:
        raise InvalidImageError("Imagem excede o limite máximo de 4 MB.")

    if data[:3] == b"\xff\xd8\xff":
        cleaned, removed = _strip_jpeg(data)
        mime = "image/jpeg"
    elif data.startswith(_PNG_SIG):
        cleaned, removed = _strip_png(data)
        mime = "image/png"
    elif len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        cleaned, removed = _strip_webp(data)
        mime = "image/webp"
    else:
        raise InvalidImageError(
            "Formato de imagem não suportado. Envie apenas JPEG, PNG ou WebP válidos."
        )

    digest = hashlib.sha256(cleaned).hexdigest()
    return SanitizedImage(
        mime_type=mime,
        data=cleaned,
        sha256=digest,
        metadata_bytes_removed=removed,
    )
