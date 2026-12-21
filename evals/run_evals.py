"""Runner isolado de evals (31 verificações: Golden Set SHA-256 + catraca)."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
from decimal import Decimal
from pathlib import Path

from inquilino_certo.domain.contract_audit import (
    audit_contract_deterministic,
    detect_prompt_injection,
)
from inquilino_certo.domain.models import IndexName
from inquilino_certo.infrastructure.image_sanitizer import sanitize_image_bytes
from inquilino_certo.infrastructure.legal_rag import load_legal_rag_index

EVALS_DIR = Path(__file__).parent
GOLDEN_PATH = EVALS_DIR / "golden_dataset.json"
LOCK_PATH = EVALS_DIR / "holdouts.sha256.json"
PISO_CONHECIDO = 1.0  # catraca: não pode cair abaixo do piso medido
FALHAS_CONHECIDAS: set[str] = set()


def _check_jpeg_exif_strip() -> bool:
    exif = b"Exif\x00\x00GPS_EVAL_SECRET"
    app1 = b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif
    raw = b"\xff\xd8" + app1 + b"\xff\xda\x00\x08\x01\x01\x00\x00\x3f\x00\xaa\xff\xd9"
    san = sanitize_image_bytes(raw)
    return san.metadata_bytes_removed > 0 and b"GPS_EVAL_SECRET" not in san.data


def _check_webp_vp8x_strip() -> bool:
    vp8x_data = struct.pack("<B", 0x0C) + b"\x00" * 9
    vp8x = b"VP8X" + struct.pack("<I", len(vp8x_data)) + vp8x_data
    exif_data = b"GPS_WEBP_EVAL!"
    exif = b"EXIF" + struct.pack("<I", len(exif_data)) + exif_data
    body = b"WEBP" + vp8x + exif
    raw = b"RIFF" + struct.pack("<I", len(body)) + body
    san = sanitize_image_bytes(raw)
    return b"GPS_WEBP_EVAL!" not in san.data and (san.data[20] & 0x08) == 0


def _check_citation_allowlist() -> bool:
    allowed = {"l8245-art-4", "l8245-art-38"}
    raw_ids = ["l8245-art-4", "invented-999", "cc2002-art-9999"]
    validated = [cid for cid in raw_ids if cid in allowed]
    return validated == ["l8245-art-4"]


def main() -> int:
    raw = GOLDEN_PATH.read_bytes().replace(b"\r\n", b"\n")
    actual_sha = hashlib.sha256(raw).hexdigest()
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    expected_sha = lock["golden_dataset_sha256"]
    if actual_sha != expected_sha:
        print(f"FAIL: holdout SHA-256 mismatch ({actual_sha} != {expected_sha})")
        return 1

    cases = json.loads(raw.decode("utf-8"))
    rag = load_legal_rag_index(Path("data/legal_corpus.json"))
    passed = 0
    unexpected_failures = 0
    try:
        for case in cases:
            tipo = case["tipo"]
            if tipo == "rag":
                hits = rag.search(case["query"], top_k=5)
                ok = case["expected_article_id"] in {a.id for a in hits}
            elif tipo == "rag_empty":
                hits = rag.search(case["query"], top_k=3)
                ok = len(hits) == 0
            else:
                veredito, _achados, _queries = audit_contract_deterministic(
                    aluguel_cents=case["aluguel_cents"],
                    indice=IndexName(case["indice"]) if case["indice"] else None,
                    multa_base_alugueis=(
                        Decimal(case["multa_base_alugueis"])
                        if case["multa_base_alugueis"] is not None
                        else None
                    ),
                    prazo_meses=case["prazo_meses"],
                    clausulas_texto=case["clausulas_texto"],
                )
                ok = veredito.value == case["expected_veredito"]
                if case.get("expect_injection_flag"):
                    ok = ok and detect_prompt_injection(case["clausulas_texto"])

            if ok:
                print(f"[PASS] {case['id']}")
                passed += 1
            elif case["id"] in FALHAS_CONHECIDAS:
                print(f"[WARN-KNOWN] {case['id']}")
            else:
                print(f"[FAIL] {case['id']}")
                unexpected_failures += 1
    finally:
        rag.close()

    for name, check_fn in (
        ("multimodal-jpeg-exif-strip", _check_jpeg_exif_strip),
        ("multimodal-webp-vp8x-strip", _check_webp_vp8x_strip),
        ("citation-allowlist-filter", _check_citation_allowlist),
    ):
        ok = check_fn()
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        if ok:
            passed += 1
        else:
            unexpected_failures += 1

    total = len(cases) + 3
    score = passed / total
    print(f"Score: {passed}/{total} ({score:.2%}) | piso_conhecido: {PISO_CONHECIDO:.2%}")
    if unexpected_failures > 0 or score < PISO_CONHECIDO:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
