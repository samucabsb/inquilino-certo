"""Base legal RAG híbrida (SQLite FTS5/BM25 + vetorial denso numpy + RRF) com SHA-256."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from pathlib import Path
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from opentelemetry import trace

from inquilino_certo.domain.contract_audit import LegalArticle
from inquilino_certo.infrastructure.embeddings import (
    EmbeddingBackend,
    HashNgramEmbedder,
    TransientEmbeddingError,
    normalize_pt,
    reciprocal_rank_fusion,
    tokenize_content,
)

SearchMode = Literal["hybrid", "bm25", "dense"]

_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
_ART_QUERY_RE = re.compile(r"\bart(?:igo)?\.?\s*(\d{1,4}(?:\.\d{3})*)\b", flags=re.I)
_tracer = trace.get_tracer("inquilino_certo.rag")


class LegalCorpusIntegrityError(RuntimeError):
    """Lançada quando o corpus legal está ausente, inválido ou adulterado."""


def _compute_articles_sha256(articles: list[dict[str, str]]) -> str:
    canonical = json.dumps(
        articles,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _normalize_article_number(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    return digits.lstrip("0") or "0"


class LegalRagIndex:
    """Índice híbrido em memória: SQLite FTS5 (BM25) + matriz densa numpy + RRF."""

    def __init__(
        self,
        *,
        version: str,
        sha256: str,
        articles: list[LegalArticle],
        embedder: EmbeddingBackend | None = None,
    ) -> None:
        self.version = version
        self.sha256 = sha256
        self._articles = articles
        self._by_id: dict[str, LegalArticle] = {art.id: art for art in articles}
        self._by_norm_art: dict[str, list[LegalArticle]] = {}
        self._norm_texts: dict[str, str] = {}
        for art in articles:
            num_key = _normalize_article_number(art.artigo)
            self._by_norm_art.setdefault(num_key, []).append(art)
            self._norm_texts[art.id] = normalize_pt(f"{art.citacao} {art.texto}")

        self._lock = threading.Lock()
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.execute(
                "CREATE VIRTUAL TABLE legal_fts USING fts5("
                "id UNINDEXED, lei, artigo, citacao, texto, "
                "tokenize = 'unicode61 remove_diacritics 2')"
            )
            self._conn.executemany(
                "INSERT INTO legal_fts (id, lei, artigo, citacao, texto) VALUES (?, ?, ?, ?, ?)",
                [(a.id, a.lei, a.artigo, a.citacao, a.texto) for a in articles],
            )

        selected = embedder or HashNgramEmbedder()
        docs_text = [f"{a.citacao} {a.texto}" for a in articles]
        self._doc_ids: list[str] = [a.id for a in articles]
        mat = selected.embed_texts(docs_text)
        # Se Ollama caiu durante a indexação, garante mesmo espaço vetorial para queries.
        if getattr(selected, "used_fallback", False):
            selected = HashNgramEmbedder()
            mat = selected.embed_texts(docs_text)
        self._embedder: EmbeddingBackend = selected
        self._doc_matrix: NDArray[np.float32] = mat
        self._docs_text: list[str] = docs_text
        self._fallback_embedder: HashNgramEmbedder | None = None
        self._fallback_matrix: NDArray[np.float32] | None = None

    @property
    def embedder_name(self) -> str:
        return self._embedder.name

    @property
    def embedder_kind(self) -> str:
        return self._embedder.provider_kind

    def _exact_article_hits(self, query: str) -> list[LegalArticle]:
        art_match = _ART_QUERY_RE.search(query)
        if not art_match:
            return []
        norm_num = _normalize_article_number(art_match.group(1))
        return list(self._by_norm_art.get(norm_num, ()))

    def _search_bm25(self, tokens: list[str], limit: int) -> list[str]:
        fts_terms = [t for t in tokens if len(t) >= 3]
        if not fts_terms:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in fts_terms)
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM legal_fts WHERE legal_fts MATCH ? ORDER BY bm25(legal_fts) LIMIT ?",
                (fts_query, limit),
            ).fetchall()
        return [str(r["id"]) for r in rows if str(r["id"]) in self._by_id]

    def _ensure_fallback_space(self) -> tuple[HashNgramEmbedder, NDArray[np.float32]]:
        with self._lock:
            if self._fallback_embedder is None or self._fallback_matrix is None:
                fb = HashNgramEmbedder()
                self._fallback_embedder = fb
                self._fallback_matrix = fb.embed_texts(self._docs_text)
            return self._fallback_embedder, self._fallback_matrix

    def _search_dense(self, query: str, tokens: list[str], limit: int) -> list[str]:
        if len(self._doc_ids) == 0:
            return []
        try:
            q_mat = self._embedder.embed_texts([query])
            doc_matrix = self._doc_matrix
            is_lexical = self._embedder.provider_kind == "lexical_subword_offline"
            min_sim = self._embedder.min_similarity
            if q_mat.shape[1] != doc_matrix.shape[1]:
                raise TransientEmbeddingError("Dimensão vetorial divergente.")
        except TransientEmbeddingError:
            fb, doc_matrix = self._ensure_fallback_space()
            q_mat = fb.embed_texts([query])
            is_lexical = True
            min_sim = fb.min_similarity
        scores = (doc_matrix @ q_mat[0]).astype(np.float32)
        order = np.argsort(-scores)
        content_tokens = tokenize_content(query) or [normalize_pt(t) for t in tokens if len(t) >= 3]
        prefixes = [t[:4] for t in content_tokens if len(t) >= 4]

        hits: list[str] = []
        for idx in order:
            score = float(scores[int(idx)])
            if score < min_sim:
                break
            doc_id = self._doc_ids[int(idx)]
            if is_lexical and score < 0.28:
                doc_norm = self._norm_texts[doc_id]
                if not any(pref in doc_norm for pref in prefixes):
                    continue
            hits.append(doc_id)
            if len(hits) >= limit:
                break
        return hits

    def _lexical_coverage(self, doc_id: str, query_tokens: list[str]) -> float:
        if not query_tokens:
            return 0.0
        doc_norm = self._norm_texts[doc_id]
        matched = sum(1 for tok in query_tokens if tok[:5] in doc_norm)
        return matched / len(query_tokens)

    def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        mode: SearchMode = "hybrid",
    ) -> list[LegalArticle]:
        with _tracer.start_as_current_span("rag.search") as span:
            raw_tokens = _TOKEN_RE.findall(query)
            tokens = [t for t in raw_tokens if len(t) >= 3 or t.isdigit()][:14]
            span.set_attribute("rag.mode", mode)
            span.set_attribute("rag.embedder", self.embedder_name)
            span.set_attribute("rag.embedder_kind", self.embedder_kind)
            span.set_attribute("rag.top_k", top_k)
            if not tokens:
                span.set_attribute("rag.bm25_hits", 0)
                span.set_attribute("rag.dense_hits", 0)
                span.set_attribute("rag.hits", 0)
                return []

            safe_limit = max(1, min(top_k, 10))
            candidate_k = max(safe_limit * 3, 12)
            exact_hits = self._exact_article_hits(query)

            bm25_ids = self._search_bm25(tokens, candidate_k) if mode in ("bm25", "hybrid") else []
            dense_ids = (
                self._search_dense(query, tokens, candidate_k)
                if mode in ("dense", "hybrid")
                else []
            )
            span.set_attribute("rag.bm25_hits", len(bm25_ids))
            span.set_attribute("rag.dense_hits", len(dense_ids))

            if mode == "bm25":
                ranked_ids = bm25_ids
            elif mode == "dense":
                ranked_ids = dense_ids
            else:
                fused = reciprocal_rank_fusion([bm25_ids, dense_ids], k=60, weights=[1.0, 1.0])
                q_norm = tokenize_content(query)
                # Rerank leve por cobertura lexical de prefixo (desempate determinístico).
                reranked = sorted(
                    fused,
                    key=lambda item: (
                        -(item[1] + 0.008 * self._lexical_coverage(item[0], q_norm)),
                        item[0],
                    ),
                )
                ranked_ids = [doc_id for doc_id, _score in reranked]

            merged: dict[str, LegalArticle] = {}
            for art in exact_hits:
                merged[art.id] = art
                if len(merged) >= safe_limit:
                    break
            if len(merged) < safe_limit:
                for doc_id in ranked_ids:
                    if doc_id not in merged and doc_id in self._by_id:
                        merged[doc_id] = self._by_id[doc_id]
                    if len(merged) >= safe_limit:
                        break
            results = list(merged.values())
            span.set_attribute("rag.hits", len(results))
            return results

    def get_by_id(self, article_id: str) -> LegalArticle | None:
        return self._by_id.get(article_id)

    def close(self) -> None:
        close_fn = getattr(self._embedder, "close", None)
        if callable(close_fn):
            close_fn()
        with self._lock:
            self._conn.close()


def load_legal_rag_index(
    path: Path,
    *,
    embedder: EmbeddingBackend | None = None,
) -> LegalRagIndex:
    if not path.is_file():
        raise LegalCorpusIntegrityError(f"Corpus legal não encontrado: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LegalCorpusIntegrityError("Falha ao ler JSON do corpus legal.") from exc

    if not isinstance(raw, dict):
        raise LegalCorpusIntegrityError("Formato inválido do corpus legal.")

    raw_articles = raw.get("artigos")
    expected_sha = raw.get("sha256")
    if not isinstance(raw_articles, list) or not isinstance(expected_sha, str):
        raise LegalCorpusIntegrityError("Corpus legal sem 'artigos' ou 'sha256'.")

    actual_sha = _compute_articles_sha256(raw_articles)
    if actual_sha != expected_sha:
        raise LegalCorpusIntegrityError(
            "Checksum SHA-256 do corpus legal inválido (possível adulteração)."
        )

    articles = [
        LegalArticle(
            id=str(item["id"]),
            lei=str(item["lei"]),
            artigo=str(item["artigo"]),
            citacao=str(item["citacao"]),
            url=str(item["url"]),
            texto=str(item["texto"]),
        )
        for item in raw_articles
    ]
    return LegalRagIndex(
        version=str(raw.get("version", "unknown")),
        sha256=expected_sha,
        articles=articles,
        embedder=embedder,
    )
