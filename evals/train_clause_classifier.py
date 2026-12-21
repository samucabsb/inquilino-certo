"""Treinador reprodutível (scikit-learn isolado em evals/) -> export numpy leve + SHA-256."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import StratifiedKFold

DATASET_PATH = Path("evals/clause_dataset.json")
MODEL_OUT = Path("data/clause_classifier.json")
SHA_OUT = Path("data/clause_classifier.sha256")
TOKEN_RE = re.compile(r"\b[a-z0-9]{2,}\b")


def _normalize_pt(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).lower()


def _tokenize_ngrams(text: str) -> list[str]:
    toks = TOKEN_RE.findall(_normalize_pt(text))
    bigrams = [f"{toks[i]} {toks[i + 1]}" for i in range(len(toks) - 1)]
    return [*toks, *bigrams]


def _softmax_rows(logits: np.ndarray[Any, Any], temperature: float) -> np.ndarray[Any, Any]:
    scaled = logits / max(temperature, 1e-3)
    shifted = scaled - np.max(scaled, axis=1, keepdims=True)
    exps = np.exp(shifted)
    out: np.ndarray[Any, Any] = exps / np.sum(exps, axis=1, keepdims=True)
    return out


def _numpy_predict_proba(artifact: dict[str, Any], texts: list[str]) -> np.ndarray[Any, Any]:
    vocab: dict[str, int] = artifact["vocabulary"]
    idf = np.asarray(artifact["idf"], dtype=np.float32)
    coef = np.asarray(artifact["coef"], dtype=np.float32)
    intercept = np.asarray(artifact["intercept"], dtype=np.float32)
    temperature = float(artifact["temperature"])
    n_feat = len(idf)
    mat = np.zeros((len(texts), n_feat), dtype=np.float32)
    for row_idx, text in enumerate(texts):
        counts: dict[int, int] = {}
        for tok in _tokenize_ngrams(text):
            col = vocab.get(tok)
            if col is not None:
                counts[col] = counts.get(col, 0) + 1
        for col, tf in counts.items():
            mat[row_idx, col] = (1.0 + math.log(tf)) * idf[col]
        norm = float(np.linalg.norm(mat[row_idx]))
        if norm > 1e-12:
            mat[row_idx] /= norm
    logits = mat @ coef.T + intercept
    return _softmax_rows(logits, temperature)


def _multiclass_brier(y_true_idx: np.ndarray[Any, Any], probs: np.ndarray[Any, Any]) -> float:
    one_hot = np.zeros_like(probs)
    one_hot[np.arange(len(y_true_idx)), y_true_idx] = 1.0
    return float(np.mean(np.sum((probs - one_hot) ** 2, axis=1)))


def _ece(y_true_idx: np.ndarray[Any, Any], probs: np.ndarray[Any, Any], bins: int = 10) -> float:
    confs = np.max(probs, axis=1)
    preds = np.argmax(probs, axis=1)
    accs = (preds == y_true_idx).astype(np.float64)
    total = 0.0
    n = len(y_true_idx)
    for b in range(bins):
        lo = b / bins
        hi = (b + 1) / bins
        mask = (confs > lo) & (confs <= hi) if b > 0 else (confs >= lo) & (confs <= hi)
        if np.any(mask):
            total += (np.sum(mask) / n) * abs(float(np.mean(accs[mask]) - np.mean(confs[mask])))
    return float(total)


def _fit_temperature_oof(
    x_train: Any,
    y_train: list[str],
    labels: list[str],
) -> float:
    label_to_idx = {lbl: i for i, lbl in enumerate(labels)}
    y_idx = np.asarray([label_to_idx[y] for y in y_train], dtype=np.int64)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof_logits = np.zeros((len(y_train), len(labels)), dtype=np.float64)
    for tr_i, va_i in skf.split(x_train, y_idx):
        clf = LogisticRegression(C=2.5, class_weight="balanced", max_iter=1000, random_state=42)
        clf.fit(x_train[tr_i], [y_train[i] for i in tr_i])
        scores = clf.decision_function(x_train[va_i])
        for col_i, cls_lbl in enumerate(clf.classes_):
            oof_logits[va_i, label_to_idx[str(cls_lbl)]] = scores[:, col_i]

    best_t = 1.0
    best_loss = float("inf")
    for cand in np.linspace(0.25, 2.5, 46):
        probs = _softmax_rows(oof_logits, float(cand))
        p_true = np.clip(probs[np.arange(len(y_idx)), y_idx], 1e-12, 1.0)
        nll = float(-np.mean(np.log(p_true)))
        if nll < best_loss:
            best_loss = nll
            best_t = float(cand)
    return round(best_t, 4)


def _evaluate(artifact: dict[str, Any], dataset: dict[str, Any]) -> dict[str, Any]:
    labels: list[str] = artifact["labels"]
    label_to_idx = {lbl: i for i, lbl in enumerate(labels)}

    holdout = dataset["holdout"]
    h_texts = [r["text"] for r in holdout]
    h_true = [r["label"] for r in holdout]
    h_true_idx = np.asarray([label_to_idx[y] for y in h_true], dtype=np.int64)
    h_probs = _numpy_predict_proba(artifact, h_texts)
    h_pred = [labels[int(i)] for i in np.argmax(h_probs, axis=1)]

    macro_f1 = float(f1_score(h_true, h_pred, average="macro"))
    acc = float(np.mean([t == p for t, p in zip(h_true, h_pred, strict=True)]))
    brier = _multiclass_brier(h_true_idx, h_probs)
    ece = _ece(h_true_idx, h_probs)

    pairs = dataset["shortcut_pairs"]
    f_probs = _numpy_predict_proba(artifact, [p["formal"] for p in pairs])
    i_probs = _numpy_predict_proba(artifact, [p["informal"] for p in pairs])
    agreements = 0
    formal_ok = 0
    informal_ok = 0
    high_conf_errors = 0
    for idx, pair in enumerate(pairs):
        exp = pair["label"]
        pf = labels[int(np.argmax(f_probs[idx]))]
        pi = labels[int(np.argmax(i_probs[idx]))]
        cf = float(np.max(f_probs[idx]))
        ci = float(np.max(i_probs[idx]))
        if pf == pi:
            agreements += 1
        if pf == exp:
            formal_ok += 1
        elif cf >= 0.80:
            high_conf_errors += 1
        if pi == exp:
            informal_ok += 1
        elif ci >= 0.80:
            high_conf_errors += 1

    return {
        "holdout_accuracy": round(acc, 4),
        "holdout_macro_f1": round(macro_f1, 4),
        "holdout_brier": round(brier, 4),
        "holdout_ece": round(ece, 4),
        "shortcut_formal_acc": round(formal_ok / len(pairs), 4),
        "shortcut_informal_acc": round(informal_ok / len(pairs), 4),
        "shortcut_pair_agreement": round(agreements / len(pairs), 4),
        "shortcut_high_conf_errors": high_conf_errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Treino/verificação do classificador ML calibrado")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()

    dataset: dict[str, Any] = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    if args.verify_only:
        raw_lf = MODEL_OUT.read_bytes().replace(b"\r\n", b"\n")
        actual = hashlib.sha256(raw_lf).hexdigest()
        expected = SHA_OUT.read_text(encoding="utf-8").strip()
        if actual != expected:
            print(f"FAIL: SHA-256 mismatch ({actual} != {expected})")
            return 1
        artifact = json.loads(raw_lf.decode("utf-8"))
        metrics = _evaluate(artifact, dataset)
        print("VERIFY_ONLY:", json.dumps(metrics))
        return 0 if metrics["holdout_macro_f1"] >= 0.85 and metrics["holdout_brier"] <= 0.15 else 1

    labels: list[str] = list(dataset["labels"])
    train_rows = dataset["train"]
    x_text = [r["text"] for r in train_rows]
    y_train = [r["label"] for r in train_rows]

    # Anti-leakage: holdout e shortcut_pairs NÃO são acessados no fit/temperatura.
    vec = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=1,
        max_features=600,
        strip_accents="unicode",
        lowercase=True,
        token_pattern=r"(?u)\b[a-zA-Z0-9]{2,}\b",
    )
    x_mat = vec.fit_transform(x_text)
    temperature = _fit_temperature_oof(x_mat, y_train, labels)

    clf = LogisticRegression(C=2.5, class_weight="balanced", max_iter=1000, random_state=42)
    clf.fit(x_mat, y_train)

    # Reordena linhas de coef/intercept para bater exatamente com `labels`.
    cls_to_row = {str(c): i for i, c in enumerate(clf.classes_)}
    order = [cls_to_row[lbl] for lbl in labels]
    coef = clf.coef_[order]
    intercept = clf.intercept_[order]

    trained_artifact: dict[str, Any] = {
        "schema_version": "1.0",
        "model_version": "tfidf-logreg-cal-v1",
        "labels": labels,
        "temperature": temperature,
        "vocabulary": {str(k): int(v) for k, v in sorted(vec.vocabulary_.items())},
        "idf": [round(float(x), 6) for x in vec.idf_],
        "coef": [[round(float(x), 6) for x in row] for row in coef],
        "intercept": [round(float(x), 6) for x in intercept],
    }

    # Confere paridade numérica sklearn vs pure-numpy (< 1e-4).
    sample_texts = [r["text"] for r in dataset["holdout"][:5]]
    sk_logits = clf.decision_function(vec.transform(sample_texts))[:, order]
    sk_probs = _softmax_rows(sk_logits, temperature)
    np_probs = _numpy_predict_proba(trained_artifact, sample_texts)
    max_diff = float(np.max(np.abs(sk_probs - np_probs)))
    if max_diff > 1e-4:
        print(f"FAIL: paridade sklearn vs numpy excedeu tolerância ({max_diff:.6f})")
        return 1

    metrics = _evaluate(trained_artifact, dataset)
    print(f"TRAIN_METRICS (max_parity_diff={max_diff:.2e}, T={temperature}):")
    print(json.dumps(metrics, indent=2))
    if (
        metrics["holdout_macro_f1"] < 0.85
        or metrics["holdout_brier"] > 0.15
        or metrics["shortcut_pair_agreement"] < 0.85
        or metrics["shortcut_high_conf_errors"] > 0
    ):
        print("FAIL: modelo não atingiu critérios mínimos de promoção.")
        return 1

    serialized = (
        json.dumps(trained_artifact, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        + b"\n"
    )
    if len(serialized) > 500_000:
        print(f"FAIL: artefato excedeu 500 KB ({len(serialized)} bytes)")
        return 1
    sha = hashlib.sha256(serialized).hexdigest()
    MODEL_OUT.write_bytes(serialized)
    SHA_OUT.write_text(f"{sha}\n", encoding="utf-8")
    print(f"SAVED: {MODEL_OUT} ({len(serialized)} bytes) | sha256={sha}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
