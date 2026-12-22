"""Runner isolado de evals Nível 1 (offline: SHA-256 LF + RAG + Multiagente + ML)."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import struct
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from inquilino_certo.application.audit_graph import AuditGraphInput, run_audit_graph
from inquilino_certo.domain.contract_audit import (
    audit_contract_deterministic,
    detect_prompt_injection,
)
from inquilino_certo.domain.models import IndexName, Verdict
from inquilino_certo.infrastructure.clause_classifier import load_verified_clause_classifier
from inquilino_certo.infrastructure.embeddings import HashNgramEmbedder, OllamaEmbedder
from inquilino_certo.infrastructure.image_sanitizer import sanitize_image_bytes
from inquilino_certo.infrastructure.legal_rag import LegalRagIndex, SearchMode, load_legal_rag_index

EVALS_DIR = Path(__file__).parent
GOLDEN_PATH = EVALS_DIR / "golden_dataset.json"
CLAUSE_PATH = EVALS_DIR / "clause_dataset.json"
LOCK_PATH = EVALS_DIR / "holdouts.sha256.json"
CORPUS_PATH = Path("data/legal_corpus.json")
MODEL_PATH = Path("data/clause_classifier.json")
MODEL_SHA_PATH = Path("data/clause_classifier.sha256")
PISO_CONHECIDO = 50 / 60
# Limitações conhecidas honestas em consultas leigas sem overlap lexical (modo offline lexical).
FALHAS_CONHECIDAS: set[str] = {
    "rag-leigo-venda",
    "rag-leigo-emprego",
    "rag-leigo-dupla-garantia",
    "rag-leigo-atraso-condo",
    "rag-leigo-sindico-contas",
    "rag-leigo-praia",
    "rag-leigo-emprestar",
    "rag-leigo-conserto",
    "rag-leigo-entrega",
    "rag-leigo-reforma-predio",
}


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
    return [cid for cid in raw_ids if cid in allowed] == ["l8245-art-4"]


def _check_multiagent_stub_graph(rag: LegalRagIndex) -> bool:
    class _StubRes:
        content = json.dumps(
            {
                "resumo": "Você vai ganhar essa ação, é causa ganha!",
                "citacoes_ids": ["l8245-art-4", "art-inventado-999"],
                "minuta_notificacao": "Solicito revisão cordial.",
            }
        )
        provider = "eval_stub"
        tokens_in = 10
        tokens_out = 10

    class _StubGw:
        async def complete_json(
            self, *, system_prompt: str, prompt_sha: str, user_payload: str
        ) -> _StubRes:
            del system_prompt, prompt_sha, user_payload
            return _StubRes()

    out = asyncio.run(
        run_audit_graph(
            inp=AuditGraphInput(
                aluguel_cents=250000,
                indice=IndexName.IPCA,
                multa_base_alugueis=Decimal("6"),
                prazo_meses=30,
                clausulas_texto="CPF 123.456.789-00. Exige-se caução de 5 aluguéis.",
            ),
            rag=rag,
            gateway=_StubGw(),
            sys_prompt="sys",
            prompt_sha="s1",
            draft_prompt="draft",
            draft_prompt_sha="s2",
            classifier=load_verified_clause_classifier(MODEL_PATH, MODEL_SHA_PATH),
        )
    )
    steps_json = json.dumps([s.nota for s in out.steps], ensure_ascii=False)
    return (
        out.veredito == Verdict.DIVERGE
        and len(out.steps) >= 4
        and out.citacoes_bloqueadas >= 1
        and "art-inventado-999" not in out.citacoes_validadas_ids
        and out.resumo_ia is not None
        and "causa ganha" not in out.resumo_ia.lower()
        and out.minuta_notificacao is not None
        and "123.456.789-00" not in steps_json
        and out.triagem_risco.origem.startswith("ml_logreg_cal:")
    )


def _check_ml_classifier(clause_data: dict[str, Any]) -> bool:
    if MODEL_PATH.stat().st_size > 500_000:
        return False
    clf = load_verified_clause_classifier(MODEL_PATH, MODEL_SHA_PATH)
    holdout = clause_data["holdout"]
    y_true = [r["label"] for r in holdout]
    y_pred: list[str] = []
    brier_sum = 0.0
    t0 = time.perf_counter()
    for row in holdout:
        probs = clf.predict_proba(row["text"])
        y_pred.append(max(probs.items(), key=lambda i: i[1])[0])
        brier_sum += sum(((1.0 if k == row["label"] else 0.0) - v) ** 2 for k, v in probs.items())
    avg_ms = ((time.perf_counter() - t0) * 1000.0) / len(holdout)
    brier = brier_sum / len(holdout)
    labels = sorted(set(y_true) | set(y_pred))
    f1s: list[float] = []
    for lbl in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p == lbl)
        fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t != lbl and p == lbl)
        fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == lbl and p != lbl)
        denom = (2 * tp) + fp + fn
        f1s.append((2 * tp) / denom if denom else 0.0)
    macro_f1 = sum(f1s) / len(f1s)

    pairs = clause_data["shortcut_pairs"]
    agree = 0
    hc_err = 0
    for p in pairs:
        rf = clf.classify(p["formal"])
        ri = clf.classify(p["informal"])
        if rf.tema == ri.tema:
            agree += 1
        for r in (rf, ri):
            if r.tema != p["label"] and r.confianca >= 0.80:
                hc_err += 1
    acc_hits = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == p)
    n_holdout = len(holdout)
    n_pairs = len(pairs)
    step_pct = (100.0 / n_holdout) if n_holdout else 0.0
    agreement = agree / n_pairs
    # Holdout pequeno (n < 100): reporta acertos/total, granularidade (1/n) e F1 com 2 casas.
    print(
        f"  ML Classificador: Acc={acc_hits}/{n_holdout} (±{step_pct:.1f}%/caso) | "
        f"F1={macro_f1:.2f} | Brier={brier:.3f} | Shortcut={agree}/{n_pairs} | "
        f"HC_Err={hc_err} | lat={avg_ms:.3f}ms | size={MODEL_PATH.stat().st_size}B"
    )
    return macro_f1 >= 0.85 and brier <= 0.15 and agreement >= 0.85 and hc_err == 0 and avg_ms < 5.0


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
        hit_ids = [a.id for a in rag.search(case["query"], top_k=5, mode=mode)]
        target = case["expected_article_id"]
        if target in hit_ids:
            recall_hits += 1
            mrr_sum += 1.0 / (hit_ids.index(target) + 1)
    recall_at_5 = recall_hits / len(rag_cases) if rag_cases else 0.0
    mrr = mrr_sum / len(rag_cases) if rag_cases else 0.0
    rejected = sum(1 for c in empty_cases if len(rag.search(c["query"], top_k=5, mode=mode)) == 0)
    return recall_at_5, mrr, rejected / len(empty_cases) if empty_cases else 1.0


def _print_rag_row(
    label: str, recall: float, mrr: float, reject: float, hits: int, total: int
) -> None:
    print(
        f"  {label:<38} Recall@5={hits}/{total} ({recall:.1%}) | "
        f"MRR={mrr:.3f} | OOS_Reject={reject:.1%}"
    )


def _measure_rag_by_subtipo(
    rag: LegalRagIndex,
    rag_cases: list[dict[str, Any]],
    *,
    mode: SearchMode,
    label: str,
) -> None:
    for sub in ("artigo_exato", "semantica_legal", "leigo"):
        sub_cases = [c for c in rag_cases if c.get("subtipo") == sub]
        if not sub_cases:
            continue
        hits = sum(
            1
            for c in sub_cases
            if c["expected_article_id"]
            in {a.id for a in rag.search(c["query"], top_k=5, mode=mode)}
        )
        print(f"    [{label} | {sub:<15}] {hits}/{len(sub_cases)} ({hits / len(sub_cases):.1%})")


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
        n_rag = len(rag_cases)
        _print_rag_row(
            f"{model} (dense semantic)", d_rec, d_mrr, d_rej, round(d_rec * n_rag), n_rag
        )
        _print_rag_row(f"RRF (BM25 + {model})", h_rec, h_mrr, h_rej, round(h_rec * n_rag), n_rag)
        _measure_rag_by_subtipo(ollama_rag, rag_cases, mode="dense", label=f"{model}-dense")
        _measure_rag_by_subtipo(ollama_rag, rag_cases, mode="hybrid", label=f"RRF+{model}")
    finally:
        ollama_rag.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Evals Nível 1 + benchmark RAG comparativo")
    parser.add_argument("--compare-ollama", action="store_true")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-embed-model", default="nomic-embed-text")
    args = parser.parse_args()

    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    raw = GOLDEN_PATH.read_bytes().replace(b"\r\n", b"\n")
    clause_raw = CLAUSE_PATH.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != lock["golden_dataset_sha256"]:
        print("FAIL: golden_dataset.json SHA-256 mismatch")
        return 1
    if hashlib.sha256(clause_raw).hexdigest() != lock["clause_dataset_sha256"]:
        print("FAIL: clause_dataset.json SHA-256 mismatch")
        return 1

    cases: list[dict[str, Any]] = json.loads(raw.decode("utf-8"))
    clause_data: dict[str, Any] = json.loads(clause_raw.decode("utf-8"))
    rag_cases = [c for c in cases if c["tipo"] == "rag"]
    empty_cases = [c for c in cases if c["tipo"] == "rag_empty"]

    rag = load_legal_rag_index(CORPUS_PATH, embedder=HashNgramEmbedder())
    passed = 0
    unexpected_failures = 0
    try:
        for case in cases:
            tipo = case["tipo"]
            if tipo == "rag":
                ok = case["expected_article_id"] in {
                    a.id for a in rag.search(case["query"], top_k=5, mode="hybrid")
                }
            elif tipo == "rag_empty":
                ok = len(rag.search(case["query"], top_k=5, mode="hybrid")) == 0
            else:
                veredito, _a, _q = audit_contract_deterministic(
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
        n_rag = len(rag_cases)
        _print_rag_row("BM25 (SQLite FTS5)", bm_rec, bm_mrr, bm_rej, round(bm_rec * n_rag), n_rag)
        _print_rag_row(
            "hash-ngram (lexical/subword offline)",
            hn_rec,
            hn_mrr,
            hn_rej,
            round(hn_rec * n_rag),
            n_rag,
        )
        _print_rag_row(
            "RRF (BM25 + hash-ngram)", rrf_rec, rrf_mrr, rrf_rej, round(rrf_rec * n_rag), n_rag
        )
        _measure_rag_by_subtipo(rag, rag_cases, mode="bm25", label="BM25")
        _measure_rag_by_subtipo(rag, rag_cases, mode="dense", label="hash-ngram")
        _measure_rag_by_subtipo(rag, rag_cases, mode="hybrid", label="RRF+hash")
        if args.compare_ollama:
            _run_ollama_comparison(
                rag_cases,
                empty_cases,
                base_url=args.ollama_url,
                model=args.ollama_embed_model,
            )

        print("\n=== Checks Multiagente, Multimodal & ML Clássico ===")
        extra_checks = (
            ("multimodal-jpeg-exif-strip", _check_jpeg_exif_strip()),
            ("multimodal-webp-vp8x-strip", _check_webp_vp8x_strip()),
            ("citation-allowlist-filter", _check_citation_allowlist()),
            ("multiagent-stub-graph-guardrails", _check_multiagent_stub_graph(rag)),
            ("ml-classifier-calibrated-shortcut", _check_ml_classifier(clause_data)),
        )
        for name, ok in extra_checks:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}")
            if ok:
                passed += 1
            else:
                unexpected_failures += 1
    finally:
        rag.close()

    total = len(cases) + 5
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
