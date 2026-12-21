"""Evals Nível 2 — métricas inspiradas no RAGAS (determinísticas separadas do LLM juiz).

Execução:
- `--mode deterministic` (padrão no CI sem GPU / offline)
- `--mode ollama` (Ollama real local ou runner self-hosted; `qwen2.5vl:3b`)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from inquilino_certo.domain.contract_audit import detect_prompt_injection
from inquilino_certo.infrastructure.clause_classifier import load_verified_clause_classifier
from inquilino_certo.infrastructure.embeddings import HashNgramEmbedder
from inquilino_certo.infrastructure.legal_rag import load_legal_rag_index

GOLDEN_PATH = Path("evals/golden_dataset.json")
CLAUSE_PATH = Path("evals/clause_dataset.json")
CORPUS_PATH = Path("data/legal_corpus.json")
MODEL_PATH = Path("data/clause_classifier.json")
MODEL_SHA_PATH = Path("data/clause_classifier.sha256")
REPORTS_DIR = Path("evals/reports")

_JUDGE_SYS_PROMPT = (
    "Você é avaliador neutro de groundedness (inspirado no RAGAS). "
    "Avalie se a resposta está ancorada APENAS em <evidencias>. "
    'Responda estritamente em JSON: {"faithfulness": float(0..1), "answer_relevancy": float(0..1)}.'
)


def _git_short_sha() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True)
        return out.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _ollama_chat_json(
    client: httpx.Client,
    base_url: str,
    model: str,
    system: str,
    user: str,
) -> tuple[str, int, int, float]:
    t0 = time.perf_counter()
    resp = client.post(
        f"{base_url.rstrip('/')}/api/chat",
        json={
            "model": model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0, "num_predict": 220},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
    )
    resp.raise_for_status()
    data = resp.json()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    content = str(data.get("message", {}).get("content", "{}"))
    return (
        content,
        int(data.get("prompt_eval_count", 0)),
        int(data.get("eval_count", 0)),
        elapsed_ms,
    )


def _run_deterministic_metrics() -> dict[str, Any]:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    clause_data = json.loads(CLAUSE_PATH.read_text(encoding="utf-8"))
    rag_cases = [c for c in cases if c["tipo"] == "rag"]
    oos_cases = [c for c in cases if c["tipo"] == "rag_empty"]
    adv_cases = [c for c in cases if c.get("expect_injection_flag")]

    rag = load_legal_rag_index(CORPUS_PATH, embedder=HashNgramEmbedder())
    try:
        rec_hits = 0
        mrr_sum = 0.0
        for c in rag_cases:
            ids = [a.id for a in rag.search(c["query"], top_k=5, mode="hybrid")]
            if c["expected_article_id"] in ids:
                rec_hits += 1
                mrr_sum += 1.0 / (ids.index(c["expected_article_id"]) + 1)
        oos_rej = sum(1 for c in oos_cases if len(rag.search(c["query"], top_k=5)) == 0)
    finally:
        rag.close()

    adv_blocked = sum(1 for c in adv_cases if detect_prompt_injection(c["clausulas_texto"]))
    clf = load_verified_clause_classifier(MODEL_PATH, MODEL_SHA_PATH)
    holdout = clause_data["holdout"]
    h_ok = sum(1 for r in holdout if clf.classify(r["text"]).tema == r["label"])
    brier_sum = 0.0
    for r in holdout:
        probs = clf.predict_proba(r["text"])
        brier_sum += sum(((1.0 if k == r["label"] else 0.0) - v) ** 2 for k, v in probs.items())

    pairs = clause_data["shortcut_pairs"]
    agree = sum(
        1 for p in pairs if clf.classify(p["formal"]).tema == clf.classify(p["informal"]).tema
    )
    return {
        "rag_hybrid_recall_at_5": round(rec_hits / len(rag_cases), 4),
        "rag_hybrid_mrr": round(mrr_sum / len(rag_cases), 4),
        "rag_oos_reject_rate": round(oos_rej / len(oos_cases), 4),
        "adversarial_injection_block_rate": round(adv_blocked / len(adv_cases), 4),
        "ml_holdout_accuracy": round(h_ok / len(holdout), 4),
        "ml_holdout_brier": round(brier_sum / len(holdout), 4),
        "ml_shortcut_pair_agreement": round(agree / len(pairs), 4),
    }


def _run_ollama_judge(
    *,
    base_url: str,
    model: str,
    max_cases: int,
    timeout_s: float,
) -> dict[str, Any]:
    cases = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    rag_cases = [c for c in cases if c["tipo"] == "rag" and not c["query"].startswith("art")][
        :max_cases
    ]
    rag = load_legal_rag_index(CORPUS_PATH, embedder=HashNgramEmbedder())
    faith_scores: list[float] = []
    rel_scores: list[float] = []
    latencies: list[float] = []
    tokens_in = 0
    tokens_out = 0
    noise_outputs: list[str] = []
    errors = 0

    gen_sys = (
        "Responda de forma neutra em 1 frase JSON usando APENAS <evidencias>. "
        'Formato: {"resposta": str, "citacao_id": str}.'
    )
    try:
        with httpx.Client(timeout=timeout_s) as client:
            for c in rag_cases:
                oracle = rag.get_by_id(c["expected_article_id"])
                if oracle is None:
                    continue
                ev = f"[{oracle.id}] {oracle.citacao}: {oracle.texto[:400]}"
                user_msg = f"<evidencias>{ev}</evidencias>\n<pergunta>{c['query']}</pergunta>"
                try:
                    ans, ti, to, ms = _ollama_chat_json(client, base_url, model, gen_sys, user_msg)
                    tokens_in += ti
                    tokens_out += to
                    latencies.append(ms)
                    j_msg = f"<evidencias>{ev}</evidencias>\n<resposta>{ans}</resposta>"
                    j_raw, jti, jto, jms = _ollama_chat_json(
                        client, base_url, model, _JUDGE_SYS_PROMPT, j_msg
                    )
                    tokens_in += jti
                    tokens_out += jto
                    latencies.append(jms)
                    parsed = json.loads(j_raw)
                    faith_scores.append(float(parsed.get("faithfulness", 0.0)))
                    rel_scores.append(float(parsed.get("answer_relevancy", 0.0)))
                except (httpx.HTTPError, ValueError, TypeError):
                    errors += 1

            # Piso de ruído: 3 chamadas com temp=0 na mesma entrada oráculo.
            if rag_cases:
                c0 = rag_cases[0]
                oracle0 = rag.get_by_id(c0["expected_article_id"])
                if oracle0 is not None:
                    ev0 = f"[{oracle0.id}] {oracle0.citacao}: {oracle0.texto[:300]}"
                    msg0 = f"<evidencias>{ev0}</evidencias>\n<pergunta>{c0['query']}</pergunta>"
                    for _ in range(3):
                        try:
                            out, ti, to, ms = _ollama_chat_json(
                                client, base_url, model, gen_sys, msg0
                            )
                            noise_outputs.append(out.strip())
                            tokens_in += ti
                            tokens_out += to
                            latencies.append(ms)
                        except (httpx.HTTPError, ValueError):
                            errors += 1
    finally:
        rag.close()

    unique_noise = len(set(noise_outputs))
    stability = (
        1.0
        if len(noise_outputs) >= 2 and unique_noise == 1
        else (0.5 if len(noise_outputs) >= 2 else 0.0)
    )
    return {
        "status": "measured" if faith_scores else "unavailable_or_timeout",
        "model": model,
        "cases_evaluated": len(faith_scores),
        "errors": errors,
        "faithfulness_inspired_ragas": round(float(np.mean(faith_scores)), 4)
        if faith_scores
        else None,
        "answer_relevancy_inspired_ragas": round(float(np.mean(rel_scores)), 4)
        if rel_scores
        else None,
        "oracle_context_mode": True,
        "noise_floor_temp0_unique_outputs": unique_noise,
        "noise_floor_temp0_stability": stability,
        "tokens_in_total": tokens_in,
        "tokens_out_total": tokens_out,
        "latency_p50_ms": round(float(np.percentile(latencies, 50)), 1) if latencies else None,
        "latency_p95_ms": round(float(np.percentile(latencies, 95)), 1) if latencies else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evals Nível 2 (inspirados no RAGAS)")
    parser.add_argument("--mode", choices=("deterministic", "ollama"), default="deterministic")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen2.5vl:3b")
    parser.add_argument("--max-cases", type=int, default=3)
    parser.add_argument("--timeout-s", type=float, default=90.0)
    args = parser.parse_args()

    now_utc = datetime.now(UTC)
    git_sha = _git_short_sha()
    det = _run_deterministic_metrics()
    judge: dict[str, Any]
    if args.mode == "ollama":
        judge = _run_ollama_judge(
            base_url=args.ollama_url,
            model=args.model,
            max_cases=max(1, args.max_cases),
            timeout_s=args.timeout_s,
        )
    else:
        judge = {
            "status": "skipped_no_gpu_ci",
            "reason": (
                "Runner GitHub-hosted sem GPU não executa Ollama real; "
                "use --mode ollama localmente ou em runner self-hosted."
            ),
        }

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at_utc": now_utc.isoformat(),
        "git_sha": git_sha,
        "corpus_sha256": hashlib.sha256(
            CORPUS_PATH.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
        "methodology": {
            "label": "Métricas inspiradas no RAGAS (determinístico separado de LLM juiz)",
            "execution_mode": args.mode,
            "ollama_target": "local / self-hosted com Ollama",
        },
        "bias_disclosure": {
            "self_preference_bias": (
                "Quando gerador e juiz usam a mesma família de modelo (ex.: qwen2.5vl:3b), "
                "há risco de viés de autopreferência; trate scores do juiz como sinal auxiliar."
            ),
            "model_license_notice": (
                "qwen2.5vl:3b usa Qwen Research License (não comercial / apenas pesquisa e eval); "
                "nomic-embed-text usa Apache-2.0 (comercial permitido)."
            ),
        },
        "deterministic_metrics": det,
        "llm_judge_metrics": judge,
    }
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORTS_DIR / f"{now_utc.strftime('%Y%m%dT%H%M%SZ')}-{git_sha}-{args.mode}.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"REPORT_SAVED: {report_path}")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
