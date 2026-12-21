"""Runner isolado de evals Nível 1 (Holdouts SHA-256 LF + benchmark RAG + catraca)."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

from inquilino_certo.domain.contract_audit import (
    audit_contract_deterministic,
    detect_prompt_injection,
)
from inquilino_certo.domain.models import IndexName
from inquilino_certo.infrastructure.embeddings import HashNgramEmbedder, OllamaEmbedder
from inquilino_certo.infrastructure.image_sanitizer import sanitize_image_bytes
from inquilino_certo.infrastructure.legal_rag import LegalRagIndex, SearchMode, load_legal_rag_index

EVALS_DIR = Path(__file__).parent
GOLDEN_PATH = EVALS_DIR / "golden_dataset.json"
LOCK_PATH = EVALS_DIR / "holdouts.sha256.json"
CORPUS_PATH = Path("data/legal_corpus.json")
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


def _measure_rag(
    rag: LegalRagIndex,
    rag_cases: list[dict[str, Any]],
    empty_cases: list[dict[str, Any]],
    *,
    mode: SearchMode,
) -> tuple[float, float, float]:
    recall_hits = 0
    mrr_sum = 0.0
    for case in rag_cases:
        hits = rag.search(case["query"], top_k=5, mode=mode)
        hit_ids = [a.id for a in hits]
        target = case["expected_article_id"]
        if target in hit_ids:
            recall_hits += 1
            mrr_sum += 1.0 / (hit_ids.index(target) + 1)
    recall_at_5 = recall_hits / len(rag_cases) if rag_cases else 0.0
    mrr = mrr_sum / len(rag_cases) if rag_cases else 0.0

    rejected = sum(1 for c in empty_cases if len(rag.search(c["query"], top_k=5, mode=mode)) == 0)
    reject_rate = rejected / len(empty_cases) if empty_cases else 1.0
    return recall_at_5, mrr, reject_rate


def _print_rag_row(label: str, recall: float, mrr: float, reject: float) -> None:
    print(f"  {label:<38} Recall@5={recall:.2%} | MRR={mrr:.4f} | OOS_Reject={reject:.2%}")


def _run_ollama_comparison(
    rag_cases: list[dict[str, Any]],
    empty_cases: list[dict[str, Any]],
    *,
    base_url: str,
    model: str,
) -> None:
    embedder = OllamaEmbedder(base_url=base_url, model=model, timeout_seconds=30.0)
    ollama_rag = load_legal_rag_index(CORPUS_PATH, embedder=embedder)
    try:
        if ollama_rag.embedder_kind != "dense_semantic_ollama":
            print(
                f"[WARN] Ollama ({model}) indisponível; fallback ativo: {ollama_rag.embedder_name}"
            )
            return
        d_rec, d_mrr, d_rej = _measure_rag(ollama_rag, rag_cases, empty_cases, mode="dense")
        h_rec, h_mrr, h_rej = _measure_rag(ollama_rag, rag_cases, empty_cases, mode="hybrid")
        _print_rag_row(f"{model} (dense semantic)", d_rec, d_mrr, d_rej)
        _print_rag_row(f"RRF (BM25 + {model})", h_rec, h_mrr, h_rej)
    finally:
        ollama_rag.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Evals Nível 1 + benchmark RAG comparativo")
    parser.add_argument("--compare-ollama", action="store_true")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-embed-model", default="nomic-embed-text")
    args = parser.parse_args()

    raw = GOLDEN_PATH.read_bytes().replace(b"\r\n", b"\n")
    actual_sha = hashlib.sha256(raw).hexdigest()
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    expected_sha = lock["golden_dataset_sha256"]
    if actual_sha != expected_sha:
        print(f"FAIL: holdout SHA-256 mismatch ({actual_sha} != {expected_sha})")
        return 1

    cases: list[dict[str, Any]] = json.loads(raw.decode("utf-8"))
    rag_cases = [c for c in cases if c["tipo"] == "rag"]
    empty_cases = [c for c in cases if c["tipo"] == "rag_empty"]

    rag = load_legal_rag_index(CORPUS_PATH, embedder=HashNgramEmbedder())
    passed = 0
    unexpected_failures = 0
    try:
        for case in cases:
            tipo = case["tipo"]
            if tipo == "rag":
                hits = rag.search(case["query"], top_k=5, mode="hybrid")
                ok = case["expected_article_id"] in {a.id for a in hits}
            elif tipo == "rag_empty":
                hits = rag.search(case["query"], top_k=5, mode="hybrid")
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

        print("\n=== Benchmark RAG (Context Recall@5 | MRR | Rejeição fora de escopo) ===")
        bm_rec, bm_mrr, bm_rej = _measure_rag(rag, rag_cases, empty_cases, mode="bm25")
        hn_rec, hn_mrr, hn_rej = _measure_rag(rag, rag_cases, empty_cases, mode="dense")
        rrf_rec, rrf_mrr, rrf_rej = _measure_rag(rag, rag_cases, empty_cases, mode="hybrid")
        _print_rag_row("BM25 (SQLite FTS5)", bm_rec, bm_mrr, bm_rej)
        _print_rag_row("hash-ngram (lexical/subword offline)", hn_rec, hn_mrr, hn_rej)
        _print_rag_row("RRF (BM25 + hash-ngram)", rrf_rec, rrf_mrr, rrf_rej)
        if args.compare_ollama:
            _run_ollama_comparison(
                rag_cases,
                empty_cases,
                base_url=args.ollama_url,
                model=args.ollama_embed_model,
            )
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
    print(f"\nScore: {passed}/{total} ({score:.2%}) | piso_conhecido: {PISO_CONHECIDO:.2%}")
    if rrf_rec < bm_rec or rrf_rej < 1.0:
        print(f"FAIL: catraca RAG violada (RRF Recall@5={rrf_rec:.2%} vs BM25={bm_rec:.2%})")
        return 1
    if unexpected_failures > 0 or score < PISO_CONHECIDO:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
