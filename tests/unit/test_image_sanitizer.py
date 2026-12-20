import struct

import pytest

from inquilino_certo.infrastructure.image_sanitizer import (
    MAX_IMAGE_BYTES,
    InvalidImageError,
    sanitize_image_bytes,
)


def _build_synthetic_jpeg_with_exif() -> bytes:
    exif_payload = b"Exif\x00\x00GPS_SECRET_COORD_12345"
    app1 = b"\xff\xe1" + struct.pack(">H", len(exif_payload) + 2) + exif_payload
    com_payload = b"camera-comment-secret"
    com = b"\xff\xfe" + struct.pack(">H", len(com_payload) + 2) + com_payload
    sof_like = b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xaa\xbb\xff\xd9"
    return b"\xff\xd8" + b"\xff\xe0\x00\x04\x00\x00" + app1 + com + sof_like


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + chunk_type + data + b"\x00\x00\x00\x00"


def _build_synthetic_png_with_metadata() -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = _png_chunk(b"IHDR", b"\x00" * 13)
    exif = _png_chunk(b"eXIf", b"GPS_PNG_SECRET")
    text = _png_chunk(b"tEXt", b"Author\x00SecretName")
    idat = _png_chunk(b"IDAT", b"\x01\x02\x03")
    iend = _png_chunk(b"IEND", b"")
    return sig + ihdr + exif + text + idat + iend


def _webp_chunk(chunk_id: bytes, data: bytes) -> bytes:
    pad = b"\x00" if len(data) % 2 else b""
    return chunk_id + struct.pack("<I", len(data)) + data + pad


def _build_synthetic_webp_with_exif() -> bytes:
    vp8 = _webp_chunk(b"VP8 ", b"\x11\x22\x33\x44")
    exif = _webp_chunk(b"EXIF", b"GPS_WEBP_SECRET")
    xmp = _webp_chunk(b"XMP ", b"<xmp>SECRET</xmp>")
    body = b"WEBP" + vp8 + exif + xmp
    return b"RIFF" + struct.pack("<I", len(body)) + body


def test_strip_jpeg_exif_and_com_in_bytes() -> None:
    raw = _build_synthetic_jpeg_with_exif()
    san = sanitize_image_bytes(raw)
    assert san.mime_type == "image/jpeg"
    assert san.metadata_bytes_removed > 0
    assert b"GPS_SECRET_COORD_12345" not in san.data
    assert b"camera-comment-secret" not in san.data
    assert san.data.startswith(b"\xff\xd8")
    assert san.data.endswith(b"\xff\xd9")


def test_strip_png_exif_and_text_chunks() -> None:
    raw = _build_synthetic_png_with_metadata()
    san = sanitize_image_bytes(raw)
    assert san.mime_type == "image/png"
    assert san.metadata_bytes_removed > 0
    assert b"GPS_PNG_SECRET" not in san.data
    assert b"SecretName" not in san.data
    assert b"IDAT" in san.data
    assert b"IEND" in san.data


def test_strip_webp_exif_and_xmp_chunks() -> None:
    raw = _build_synthetic_webp_with_exif()
    san = sanitize_image_bytes(raw)
    assert san.mime_type == "image/webp"
    assert san.metadata_bytes_removed > 0
    assert b"GPS_WEBP_SECRET" not in san.data
    assert b"SECRET" not in san.data
    assert san.data[:4] == b"RIFF"
    assert san.data[8:12] == b"WEBP"
    # Verifica tamanho RIFF recomputado corretamente
    riff_size = struct.unpack("<I", san.data[4:8])[0]
    assert riff_size == len(san.data) - 8


def test_reject_svg_and_oversized_images() -> None:
    with pytest.raises(InvalidImageError):
        sanitize_image_bytes(b"<svg onload='alert(1)'></svg>")
    with pytest.raises(InvalidImageError):
        sanitize_image_bytes(b"\xff\xd8\xff" + b"0" * (MAX_IMAGE_BYTES + 1))
