"""Classificador clássico leve (TF-IDF + LogReg calibrada) em numpy puro com SHA-256."""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path
from typing import cast

import numpy as np
from numpy.typing import NDArray

from inquilino_certo.application.audit_types import (
    VALID_CLAUSE_TOPICS,
    ClauseRiskTopic,
    RiskTriageResult,
)

_TOKEN_RE = re.compile(r"\b[a-z0-9]{2,}\b")


class ClassifierIntegrityError(RuntimeError):
    """Artefato de classificador ausente, inválido ou com checksum SHA-256 divergente."""


def _normalize_pt(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _tokenize_ngrams(text: str) -> list[str]:
    toks = _TOKEN_RE.findall(_normalize_pt(text))
    bigrams = [f"{toks[i]} {toks[i + 1]}" for i in range(len(toks) - 1)]
    return [*toks, *bigrams]


class NumpyClauseClassifier:
    """Inferência determinística (< 1 ms CPU) sem scikit-learn/scipy no runtime."""

    def __init__(
        self,
        *,
        model_version: str,
        labels: list[ClauseRiskTopic],
        temperature: float,
        vocabulary: dict[str, int],
        idf: NDArray[np.float32],
        coef: NDArray[np.float32],
        intercept: NDArray[np.float32],
    ) -> None:
        self._model_version = model_version
        self._labels = labels
        self._temperature = max(temperature, 1e-3)
        self._vocabulary = vocabulary
        self._idf = idf
        self._coef = coef
        self._intercept = intercept

    @property
    def origem(self) -> str:
        return f"ml_logreg_cal:{self._model_version}"

    def predict_proba(self, text: str) -> dict[ClauseRiskTopic, float]:
        vec = np.zeros(self._idf.shape[0], dtype=np.float32)
        counts: dict[int, int] = {}
        for tok in _tokenize_ngrams(text):
            col = self._vocabulary.get(tok)
            if col is not None:
                counts[col] = counts.get(col, 0) + 1
        for col, tf in counts.items():
            vec[col] = (1.0 + math.log(tf)) * float(self._idf[col])
        norm = float(np.linalg.norm(vec))
        if norm > 1e-12:
            vec /= norm
        logits = (vec @ self._coef.T + self._intercept) / self._temperature
        shifted = logits - float(np.max(logits))
        exps = np.exp(shifted)
        probs = exps / float(np.sum(exps))
        return {label: float(probs[i]) for i, label in enumerate(self._labels)}

    def classify(self, text: str) -> RiskTriageResult:
        probs = self.predict_proba(text)
        best_label, best_prob = max(probs.items(), key=lambda item: item[1])
        return RiskTriageResult(
            tema=best_label,
            confianca=round(best_prob, 4),
            origem=self.origem,
        )


def load_verified_clause_classifier(
    model_path: Path,
    sha_path: Path | None = None,
) -> NumpyClauseClassifier:
    """Carrega artefato JSON validando obrigatoriamente o SHA-256 (fail-closed)."""
    expected_sha_path = sha_path or model_path.with_suffix(".sha256")
    if not model_path.is_file() or not expected_sha_path.is_file():
        raise ClassifierIntegrityError(
            f"Artefato ou checksum ausente: {model_path} / {expected_sha_path}"
        )
    raw_lf = model_path.read_bytes().replace(b"\r\n", b"\n")
    actual_sha = hashlib.sha256(raw_lf).hexdigest()
    expected_sha = expected_sha_path.read_text(encoding="utf-8").strip()
    if actual_sha != expected_sha:
        raise ClassifierIntegrityError(
            f"Checksum SHA-256 inválido do classificador: {actual_sha} != {expected_sha}"
        )
    try:
        payload = json.loads(raw_lf.decode("utf-8"))
        raw_labels = [str(x) for x in payload["labels"]]
        invalid_labels = [lbl for lbl in raw_labels if lbl not in VALID_CLAUSE_TOPICS]
        if not raw_labels or invalid_labels:
            raise ClassifierIntegrityError(
                f"Rótulos inválidos no artefato do classificador: {invalid_labels}"
            )
        labels = [cast(ClauseRiskTopic, lbl) for lbl in raw_labels]
        vocab = {str(k): int(v) for k, v in payload["vocabulary"].items()}
        idf: NDArray[np.float32] = np.array(payload["idf"], dtype=np.float32)
        coef: NDArray[np.float32] = np.array(payload["coef"], dtype=np.float32)
        intercept: NDArray[np.float32] = np.array(payload["intercept"], dtype=np.float32)
        temperature = float(payload["temperature"])
        model_version = str(payload.get("model_version", "unknown"))
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ClassifierIntegrityError("Formato inválido do artefato do classificador.") from exc

    return NumpyClauseClassifier(
        model_version=model_version,
        labels=labels,
        temperature=temperature,
        vocabulary=vocab,
        idf=idf,
        coef=coef,
        intercept=intercept,
    )
