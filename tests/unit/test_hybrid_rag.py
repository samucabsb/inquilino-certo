"""Testes unitários e de contrato para RAG Híbrido (BM25 + embeddings + RRF)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import numpy as np
from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app
from inquilino_certo.infrastructure.ai_gateway import AIGatewayConfig
from inquilino_certo.infrastructure.embeddings import (
    HashNgramEmbedder,
    OllamaEmbedder,
    reciprocal_rank_fusion,
)
from inquilino_certo.infrastructure.legal_rag import load_legal_rag_index


def _stub_cfg() -> AIGatewayConfig:
    return AIGatewayConfig(
        provider="stub",
        model="stub",
        env="local",
        ollama_base_url="http://127.0.0.1:11434",
        groq_api_key=None,
        allow_external_llm=False,
        zdr_confirmed=False,
        timeout_seconds=2.0,
        max_input_tokens=4000,
        max_output_tokens=700,
        daily_global_quota=100,
        kill_switch=False,
    )


def test_rrf_merges_distinct_ranks_deterministically() -> None:
    fused = reciprocal_rank_fusion([["a", "b"], ["b", "c"]], k=60)
    assert fused[0][0] == "b"
    ids = [doc_id for doc_id, _score in fused]
    assert set(ids) == {"a", "b", "c"}
    assert fused[1][1] > fused[2][1]
    assert ids[1] == "a" and ids[2] == "c"
    # Empate exato desempata alfabeticamente por doc_id
    tied = reciprocal_rank_fusion([["z", "m"], ["a", "m"]], k=60)
    assert [doc_id for doc_id, _score in tied] == ["m", "a", "z"]


def test_hash_ngram_embedder_offline_lexical_subword_properties() -> None:
    embedder = HashNgramEmbedder()
    assert embedder.provider_kind == "lexical_subword_offline"
    v1 = embedder.embed_texts(["inadimplencia condominial", "inadimplente", "chocolate"])
    v2 = embedder.embed_texts(["inadimplencia condominial", "inadimplente", "chocolate"])
    np.testing.assert_allclose(v1, v2)
    norms = np.linalg.norm(v1, axis=1)
    np.testing.assert_allclose(norms, np.ones(3), atol=1e-5)
    sim_morph = float(v1[0] @ v1[1])
    sim_unrelated = float(v1[0] @ v1[2])
    assert sim_morph > sim_unrelated


def test_corpus_includes_condominio_1331_1358_and_clean_chunks() -> None:
    corpus_path = Path("data/legal_corpus.json")
    raw_bytes = corpus_path.read_bytes()
    assert len(raw_bytes) < 500_000
    data = json.loads(raw_bytes.decode("utf-8"))
    artigos = data["artigos"]
    assert len(artigos) >= 60

    canonical = json.dumps(
        artigos, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    assert hashlib.sha256(canonical).hexdigest() == data["sha256"]

    ids = {a["id"] for a in artigos}
    required_condo = {
        "cc2002-art-1331",
        "cc2002-art-1334",
        "cc2002-art-1335",
        "cc2002-art-1336",
        "cc2002-art-1341",
        "cc2002-art-1347",
        "cc2002-art-1348",
        "cc2002-art-1350",
        "cc2002-art-1351",
        "cc2002-art-1352",
        "cc2002-art-1356",
    }
    assert required_condo.issubset(ids)

    for art in artigos:
        texto = art["texto"]
        assert "[...]" not in texto
        assert "Ã§" not in texto
        assert not texto.rstrip().endswith(("SEÇÃO", "CAPÍTULO", "SUBSEÇÃO", "TÍTULO"))


def test_exact_article_boost_supports_dot_and_plain_numbers() -> None:
    rag = load_legal_rag_index(Path("data/legal_corpus.json"), embedder=HashNgramEmbedder())
    try:
        plain = rag.search("art 1336", top_k=5, mode="hybrid")
        dotted = rag.search("art. 1.336", top_k=5, mode="hybrid")
        assert plain and plain[0].id == "cc2002-art-1336"
        assert dotted and dotted[0].id == "cc2002-art-1336"
    finally:
        rag.close()


def test_hybrid_finds_condominio_and_paraphrased_queries_offline() -> None:
    rag = load_legal_rag_index(Path("data/legal_corpus.json"), embedder=HashNgramEmbedder())
    try:
        cases = (
            ("condomino inadimplente juros multa dois por cento", "cc2002-art-1336"),
            ("obras uteis necessarias voluptuarias condominio", "cc2002-art-1341"),
            ("direito preferencia venda imovel alugado", "l8245-art-27"),
        )
        for query, expected_id in cases:
            hits = rag.search(query, top_k=5, mode="hybrid")
            assert expected_id in {h.id for h in hits}, f"{query} -> {[h.id for h in hits]}"
    finally:
        rag.close()


def test_out_of_scope_queries_return_empty_all_modes() -> None:
    rag = load_legal_rag_index(Path("data/legal_corpus.json"), embedder=HashNgramEmbedder())
    try:
        queries = (
            "xyznonexistentterm",
            "bolo chocolate forno acucar",
            "placares campeonato futebol brasileiro",
            "cotacao bitcoin criptomoeda blockchain",
        )
        for mode in ("bm25", "dense", "hybrid"):
            for query in queries:
                hits = rag.search(query, top_k=5, mode=mode)
                assert hits == [], f"mode={mode} query={query} -> {[h.id for h in hits]}"
    finally:
        rag.close()


def test_ollama_embedder_falls_back_to_hash_ngram_on_error() -> None:
    fallback = HashNgramEmbedder()
    embedder = OllamaEmbedder(
        base_url="http://127.0.0.1:11434",
        model="nomic-embed-text",
        timeout_seconds=1.0,
        fallback=fallback,
    )
    mock_client = MagicMock()
    mock_client.post.side_effect = httpx.ConnectError("offline")
    with patch.object(embedder, "_client", mock_client):
        vecs = embedder.embed_texts(["multa rescisoria"])
    assert vecs.shape == (1, fallback.dim)
    assert embedder.used_fallback is True


def test_rag_endpoint_supports_mode_query_param(tmp_path: Path) -> None:
    app = create_app(
        env="local",
        db_path=tmp_path / "rag_modes.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )
    with TestClient(app) as client:
        for mode in ("hybrid", "bm25", "dense"):
            resp = client.get(f"/api/v1/rag/buscar?q=multa+condominio&mode={mode}")
            assert resp.status_code == 200
            body = resp.json()
            assert body["modo_busca"] == mode
            assert body["embedder_usado"] == "hash-ngram-v1"
        bad = client.get("/api/v1/rag/buscar?q=multa&mode=invalid")
        assert bad.status_code == 422


def test_hybrid_rag_concurrent_searches_are_thread_safe() -> None:
    from concurrent.futures import ThreadPoolExecutor

    rag = load_legal_rag_index(Path("data/legal_corpus.json"), embedder=HashNgramEmbedder())
    queries = (
        "multa rescisao antecipada aluguel",
        "caucao fiador dupla garantia",
        "reajuste anual salario minimo",
        "condominio inadimplente juros multa",
        "despesas extraordinarias locador",
    )
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [
                pool.submit(rag.search, queries[i % len(queries)], top_k=3) for i in range(80)
            ]
            results = [fut.result() for fut in futures]
        assert len(results) == 80
        assert all(len(hits) >= 1 for hits in results)
    finally:
        rag.close()
