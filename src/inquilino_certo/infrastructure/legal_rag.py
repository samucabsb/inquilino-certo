"""Base legal RAG oficial via SQLite FTS5/BM25 com verificação SHA-256."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

from opentelemetry import trace

from inquilino_certo.domain.contract_audit import LegalArticle

_TOKEN_RE = re.compile(r"[A-Za-zÀ-ÿ0-9]+")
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


class LegalRagIndex:
    """Índice SQLite FTS5 em memória (zero Vector DB dedicado até provar gargalo)."""

    def __init__(self, *, version: str, sha256: str, articles: list[LegalArticle]) -> None:
        self.version = version
        self.sha256 = sha256
        self._by_id: dict[str, LegalArticle] = {art.id: art for art in articles}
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

    def search(self, query: str, *, top_k: int = 5) -> list[LegalArticle]:
        with _tracer.start_as_current_span("rag.search") as span:
            raw_tokens = _TOKEN_RE.findall(query)
            tokens = [t for t in raw_tokens if len(t) >= 3 or t.isdigit()][:12]
            span.set_attribute("rag.top_k", top_k)
            if not tokens:
                span.set_attribute("rag.hits", 0)
                return []
            safe_limit = max(1, min(top_k, 10))

            art_match = re.search(r"\bart(?:igo)?\.?\s*(\d{1,4})\b", query, flags=re.I)
            exact_hits: list[LegalArticle] = []
            if art_match:
                art_num = art_match.group(1)
                exact_hits = [
                    a for a in self._by_id.values() if a.artigo.lower() == f"art. {art_num}".lower()
                ]

            fts_terms = [t for t in tokens if len(t) >= 3]
            fts_hits: list[LegalArticle] = []
            if fts_terms:
                fts_query = " OR ".join(f'"{t}"' for t in fts_terms)
                rows = self._conn.execute(
                    "SELECT id FROM legal_fts WHERE legal_fts MATCH ? "
                    "ORDER BY bm25(legal_fts) LIMIT ?",
                    (fts_query, safe_limit),
                ).fetchall()
                fts_hits = [self._by_id[str(r["id"])] for r in rows if str(r["id"]) in self._by_id]

            merged: dict[str, LegalArticle] = {}
            for art in (*exact_hits, *fts_hits):
                if art.id not in merged:
                    merged[art.id] = art
                if len(merged) >= safe_limit:
                    break
            results = list(merged.values())
            span.set_attribute("rag.hits", len(results))
            return results

    def get_by_id(self, article_id: str) -> LegalArticle | None:
        return self._by_id.get(article_id)

    def close(self) -> None:
        self._conn.close()


def load_legal_rag_index(path: Path) -> LegalRagIndex:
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
    )
