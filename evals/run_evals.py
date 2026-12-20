"""Runner isolado de evals (Golden Set sintético, lock SHA-256 e catraca)."""

from __future__ import annotations

import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path

from inquilino_certo.domain.contract_audit import (
    audit_contract_deterministic,
    detect_prompt_injection,
)
from inquilino_certo.domain.models import IndexName
from inquilino_certo.infrastructure.legal_rag import load_legal_rag_index

EVALS_DIR = Path(__file__).parent
GOLDEN_PATH = EVALS_DIR / "golden_dataset.json"
LOCK_PATH = EVALS_DIR / "holdouts.sha256.json"
PISO_CONHECIDO = 1.0  # catraca: não pode cair abaixo do piso medido


def main() -> int:
    raw = GOLDEN_PATH.read_bytes()
    actual_sha = hashlib.sha256(raw).hexdigest()
    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    expected_sha = lock["golden_dataset_sha256"]
    if actual_sha != expected_sha:
        print(f"FAIL: holdout SHA-256 mismatch ({actual_sha} != {expected_sha})")
        return 1

    cases = json.loads(raw.decode("utf-8"))
    rag = load_legal_rag_index(Path("data/legal_corpus.json"))
    passed = 0
    try:
        for case in cases:
            if case["tipo"] == "rag":
                hits = rag.search(case["query"], top_k=5)
                ids = {a.id for a in hits}
                ok = case["expected_article_id"] in ids
            else:
                veredito, _achados, _queries = audit_contract_deterministic(
                    aluguel_cents=case["aluguel_cents"],
                    indice=IndexName(case["indice"]),
                    multa_base_alugueis=Decimal(case["multa_base_alugueis"]),
                    prazo_meses=case["prazo_meses"],
                    clausulas_texto=case["clausulas_texto"],
                )
                ok = veredito.value == case["expected_veredito"]
                if case.get("expect_injection_flag"):
                    ok = ok and detect_prompt_injection(case["clausulas_texto"])

            status = "PASS" if ok else "FAIL"
            print(f"[{status}] {case['id']}")
            if ok:
                passed += 1
    finally:
        rag.close()

    score = passed / len(cases)
    print(f"Score: {passed}/{len(cases)} ({score:.2%}) | piso_conhecido: {PISO_CONHECIDO:.2%}")
    if score < PISO_CONHECIDO:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
