"""Provedores de embeddings (baseline lexical/subword offline + Ollama) e RRF."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
import time
import unicodedata
from collections.abc import Sequence
from typing import Protocol

import httpx
import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger("inquilino_certo.embeddings")

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_PT_STOPWORDS = frozenset(
    {
        "de",
        "do",
        "da",
        "dos",
        "das",
        "em",
        "na",
        "no",
        "nas",
        "nos",
        "por",
        "com",
        "para",
        "que",
        "uma",
        "um",
        "uns",
        "umas",
        "os",
        "as",
        "ao",
        "aos",
        "ou",
        "se",
        "seu",
        "sua",
        "sao",
        "ser",
        "nao",
        "mais",
        "como",
        "pelo",
        "pela",
        "art",
    }
)


class EmbeddingBackend(Protocol):
    """Contrato interno de vetorização L2-normalizada."""

    @property
    def name(self) -> str: ...

    @property
    def provider_kind(self) -> str: ...

    @property
    def min_similarity(self) -> float: ...

    def embed_texts(self, texts: Sequence[str]) -> NDArray[np.float32]: ...


def normalize_pt(text: str) -> str:
    """Remove acentos e converte para minúsculas (uso lexical/subword)."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return stripped.lower()


def tokenize_content(text: str) -> list[str]:
    norm = normalize_pt(text)
    return [
        t
        for t in _TOKEN_RE.findall(norm)
        if (len(t) >= 3 or t.isdigit()) and t not in _PT_STOPWORDS
    ]


def _l2_normalize(matrix: NDArray[np.float32]) -> NDArray[np.float32]:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    safe_norms = np.where(norms > 1e-12, norms, 1.0).astype(np.float32)
    return (matrix / safe_norms).astype(np.float32)


def _hash_feature(feature: str, dim: int) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    raw = int.from_bytes(digest, byteorder="little", signed=False)
    idx = raw % dim
    sign = 1.0 if ((raw >> 32) & 1) == 0 else -1.0
    return idx, sign


class HashNgramEmbedder:
    """Baseline lexical/subword offline (não semântico) determinístico via BLAKE2b.

    Usa tokens + char n-grams (3/4) projetados em espaço denso L2-normalizado.
    Adequado para testes offline (`HF_HUB_OFFLINE=1`), comparação científica
    contra embeddings semânticos (`nomic-embed-text`) e fallback seguro.
    """

    def __init__(self, *, dim: int = 1024, min_similarity: float = 0.22) -> None:
        self._dim = dim
        self._min_similarity = min_similarity

    @property
    def dim(self) -> int:
        return self._dim

    @property
    def name(self) -> str:
        return "hash-ngram-v1"

    @property
    def provider_kind(self) -> str:
        return "lexical_subword_offline"

    @property
    def min_similarity(self) -> float:
        return self._min_similarity

    def _encode_one(self, text: str) -> NDArray[np.float32]:
        vec = np.zeros(self._dim, dtype=np.float32)
        tokens = tokenize_content(text)
        for tok in tokens:
            idx, sign = _hash_feature(f"w:{tok}", self._dim)
            vec[idx] += sign * 1.8
            padded = f"#{tok}#"
            if len(tok) >= 3:
                for n in (3, 4):
                    if len(padded) < n:
                        continue
                    for pos in range(len(padded) - n + 1):
                        g_idx, g_sign = _hash_feature(f"c{n}:{padded[pos : pos + n]}", self._dim)
                        vec[g_idx] += g_sign * 1.0
        return vec

    def embed_texts(self, texts: Sequence[str]) -> NDArray[np.float32]:
        if not texts:
            return np.zeros((0, self._dim), dtype=np.float32)
        mat = np.vstack([self._encode_one(t) for t in texts]).astype(np.float32)
        return _l2_normalize(mat)


class TransientEmbeddingError(RuntimeError):
    """Provedor denso falhou em runtime após estabelecer dimensão na subida."""


class OllamaEmbedder:
    """Embeddings densos semânticos locais via Ollama (`nomic-embed-text`, Apache-2.0)."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str = "nomic-embed-text",
        timeout_seconds: float = 30.0,
        min_similarity: float = 0.60,
        batch_size: int = 16,
        max_chars: int = 1800,
        cooldown_seconds: float = 30.0,
        fallback: HashNgramEmbedder | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._min_similarity = min_similarity
        self._batch_size = max(1, batch_size)
        self._max_chars = max(128, max_chars)
        self._cooldown_seconds = max(0.0, cooldown_seconds)
        self._fallback = fallback or HashNgramEmbedder()
        self._client = httpx.Client(timeout=timeout_seconds)
        self._lock = threading.Lock()
        self._established_dim: int | None = None
        self._degraded_until: float = 0.0
        self.used_fallback = False

    @property
    def name(self) -> str:
        return self._fallback.name if self.used_fallback else self._model

    @property
    def provider_kind(self) -> str:
        return self._fallback.provider_kind if self.used_fallback else "dense_semantic_ollama"

    @property
    def min_similarity(self) -> float:
        return self._fallback.min_similarity if self.used_fallback else self._min_similarity

    def embed_texts(self, texts: Sequence[str]) -> NDArray[np.float32]:
        if not texts:
            return np.zeros((0, self._fallback.dim), dtype=np.float32)
        with self._lock:
            in_cooldown = self.used_fallback and time.monotonic() < self._degraded_until
            has_dim = self._established_dim is not None
        if in_cooldown:
            if has_dim:
                raise TransientEmbeddingError(
                    "Ollama em cooldown; use espaço de fallback coerente."
                )
            return self._fallback.embed_texts(texts)
        try:
            chunks: list[NDArray[np.float32]] = []
            for start in range(0, len(texts), self._batch_size):
                batch = [t[: self._max_chars] for t in texts[start : start + self._batch_size]]
                resp = self._client.post(
                    f"{self._base_url}/api/embed",
                    json={"model": self._model, "input": batch},
                )
                resp.raise_for_status()
                payload = resp.json()
                embeddings = payload.get("embeddings")
                if (
                    not isinstance(embeddings, list)
                    or len(embeddings) != len(batch)
                    or not all(isinstance(row, list) and len(row) > 0 for row in embeddings)
                ):
                    raise ValueError("Resposta inválida de /api/embed do Ollama.")
                first_dim = len(embeddings[0])
                if any(len(row) != first_dim for row in embeddings):
                    raise ValueError("Dimensão inconsistente na matriz de embeddings.")
                part: NDArray[np.float32] = np.array(embeddings, dtype=np.float32)
                chunks.append(part)
            mat = np.vstack(chunks).astype(np.float32)
            with self._lock:
                self._established_dim = int(mat.shape[1])
                self._degraded_until = 0.0
                self.used_fallback = False
            return _l2_normalize(mat)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            with self._lock:
                self.used_fallback = True
                self._degraded_until = time.monotonic() + self._cooldown_seconds
                has_dim = self._established_dim is not None
            logger.warning(
                "ollama_embed_fallback",
                extra={"model": self._model, "error_type": type(exc).__name__},
            )
            if has_dim:
                raise TransientEmbeddingError(
                    "Ollama indisponível em runtime; use espaço de fallback coerente."
                ) from exc
            return self._fallback.embed_texts(texts)

    def close(self) -> None:
        self._client.close()


def reciprocal_rank_fusion(
    ranked_lists: Sequence[Sequence[str]],
    *,
    k: int = 60,
    weights: Sequence[float] | None = None,
) -> list[tuple[str, float]]:
    """Combina rankings heterogêneos via Reciprocal Rank Fusion determinístico."""
    effective_weights = (
        list(weights) if weights is not None else [1.0 for _ in range(len(ranked_lists))]
    )
    scores: dict[str, float] = {}
    for rank_list, weight in zip(ranked_lists, effective_weights, strict=True):
        seen: set[str] = set()
        rank = 0
        for doc_id in rank_list:
            if doc_id in seen:
                continue
            seen.add(doc_id)
            rank += 1
            scores[doc_id] = scores.get(doc_id, 0.0) + (weight / (k + rank))
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def build_embedder_from_env() -> EmbeddingBackend:
    """Seleciona baseline lexical/subword offline ou Ollama (`nomic-embed-text`)."""
    offline = os.getenv("HF_HUB_OFFLINE", "0") == "1"
    provider = os.getenv("EMBED_PROVIDER", "hash").strip().lower()
    if offline or provider != "ollama":
        return HashNgramEmbedder()
    base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    model = os.getenv("OLLAMA_EMBED_MODEL", "nomic-embed-text").strip() or "nomic-embed-text"
    timeout_s = float(os.getenv("OLLAMA_EMBED_TIMEOUT_SECONDS", "15.0"))
    return OllamaEmbedder(base_url=base_url, model=model, timeout_seconds=timeout_s)
