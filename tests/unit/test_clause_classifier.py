"""Testes unitários e de integração TDD do classificador ML calibrado (pure numpy)."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from inquilino_certo.api.app import create_app
from inquilino_certo.infrastructure.ai_gateway import AIGatewayConfig
from inquilino_certo.infrastructure.clause_classifier import (
    ClassifierIntegrityError,
    load_verified_clause_classifier,
)

MODEL_PATH = Path("data/clause_classifier.json")
SHA_PATH = Path("data/clause_classifier.sha256")
DATASET_PATH = Path("evals/clause_dataset.json")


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


def _macro_f1(y_true: list[str], y_pred: list[str]) -> float:
    labels = sorted(set(y_true) | set(y_pred))
    f1s: list[float] = []
    for label in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == label and p == label)
        fp = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t != label and p == label)
        fn = sum(1 for t, p in zip(y_true, y_pred, strict=True) if t == label and p != label)
        denom = (2 * tp) + fp + fn
        f1s.append((2 * tp) / denom if denom else 0.0)
    return sum(f1s) / len(f1s) if f1s else 0.0


def test_sha256_mismatch_raises_integrity_error(tmp_path: Path) -> None:
    bad_model = tmp_path / "clause_classifier.json"
    bad_sha = tmp_path / "clause_classifier.sha256"
    bad_model.write_bytes(MODEL_PATH.read_bytes() + b" ")
    bad_sha.write_text(SHA_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(ClassifierIntegrityError):
        load_verified_clause_classifier(bad_model, bad_sha)


def test_model_artifact_exists_and_under_500kb() -> None:
    assert MODEL_PATH.is_file()
    assert SHA_PATH.is_file()
    assert MODEL_PATH.stat().st_size < 500_000
    clf = load_verified_clause_classifier(MODEL_PATH, SHA_PATH)
    assert clf.origem.startswith("ml_logreg_cal:")


def test_inference_under_5ms_cpu_and_calibrated_probabilities() -> None:
    clf = load_verified_clause_classifier(MODEL_PATH, SHA_PATH)
    sample = "Exige-se caução de 5 meses e fiador solidário simultaneamente."
    # Warm-up
    clf.predict_proba(sample)
    t0 = time.perf_counter()
    for _ in range(50):
        probs = clf.predict_proba(sample)
    avg_ms = ((time.perf_counter() - t0) * 1000.0) / 50.0
    assert avg_ms < 5.0, f"Latência média acima do teto: {avg_ms:.3f} ms"
    assert abs(sum(probs.values()) - 1.0) < 1e-4
    tri = clf.classify(sample)
    assert 0.0 < tri.confianca <= 1.0
    assert tri.origem.startswith("ml_logreg_cal:")


def test_explicit_negations_classified_as_normal() -> None:
    clf = load_verified_clause_classifier(MODEL_PATH, SHA_PATH)
    negated = (
        "Não será exigido fiador nem caução neste contrato.",
        "É vedada a vinculação ao salário mínimo ou dólar.",
        "Fica dispensada qualquer caução acima de 3 meses.",
    )
    for text in negated:
        res = clf.classify(text)
        assert res.tema == "normal", f"{text} -> {res}"


def test_shortcut_learning_formal_vs_informal_parity() -> None:
    clf = load_verified_clause_classifier(MODEL_PATH, SHA_PATH)
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    pairs = dataset["shortcut_pairs"]
    assert len(pairs) >= 10
    agreements = 0
    high_conf_errors = 0
    for pair in pairs:
        expected = pair["label"]
        res_f = clf.classify(pair["formal"])
        res_i = clf.classify(pair["informal"])
        if res_f.tema == res_i.tema:
            agreements += 1
        for res in (res_f, res_i):
            if res.tema != expected and res.confianca >= 0.80:
                high_conf_errors += 1
    assert agreements / len(pairs) >= 0.85
    assert high_conf_errors == 0


def test_holdout_macro_f1_and_brier_threshold() -> None:
    clf = load_verified_clause_classifier(MODEL_PATH, SHA_PATH)
    dataset = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    holdout = dataset["holdout"]
    y_true = [row["label"] for row in holdout]
    y_pred: list[str] = []
    brier_sum = 0.0
    for row in holdout:
        probs = clf.predict_proba(row["text"])
        pred = max(probs.items(), key=lambda item: item[1])[0]
        y_pred.append(pred)
        brier_sum += sum(((1.0 if k == row["label"] else 0.0) - v) ** 2 for k, v in probs.items())
    brier = brier_sum / len(holdout)
    macro = _macro_f1(y_true, y_pred)
    assert macro >= 0.85, f"macro_f1={macro:.4f}"
    assert brier <= 0.15, f"brier={brier:.4f}"


def test_api_uses_calibrated_ml_classifier_in_audit_graph(tmp_path: Path) -> None:
    app = create_app(
        env="local",
        db_path=tmp_path / "ml.db",
        snapshot_path=Path("data/indices_snapshot.json"),
        corpus_path=Path("data/legal_corpus.json"),
        static_web_dir=tmp_path / "no_static",
        ai_gateway_config=_stub_cfg(),
    )
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/contratos/auditar",
            json={
                "confirmado_pelo_usuario": True,
                "aluguel_cents": 250000,
                "indice": "IPCA",
                "multa_base_alugueis": "6",
                "prazo_meses": 30,
                "clausulas_texto": "Exige-se caução de 5 aluguéis.",
            },
        )
        assert resp.status_code == 200
        tri = resp.json()["triagem_risco"]
        assert tri is not None
        assert tri["origem"].startswith("ml_logreg_cal:")


def test_ml_classifier_seam_routes_queries_in_audit_graph() -> None:
    import asyncio

    from inquilino_certo.application.audit_graph import AuditGraphInput, run_audit_graph
    from inquilino_certo.application.audit_types import TOPIC_QUERIES, VALID_CLAUSE_TOPICS
    from inquilino_certo.domain.contract_audit import LegalArticle

    clf = load_verified_clause_classifier(MODEL_PATH, SHA_PATH)

    class _SpyRag:
        def __init__(self) -> None:
            self.queries: list[str] = []

        def search(self, query: str, *, top_k: int = 5) -> list[LegalArticle]:
            del top_k
            self.queries.append(query)
            return [
                LegalArticle(
                    id="l8245-art-38",
                    lei="Lei nº 8.245/1991",
                    artigo="Art. 38",
                    citacao="Lei nº 8.245/1991, art. 38",
                    url="https://www.planalto.gov.br/ccivil_03/leis/l8245compilado.htm",
                    texto="Caução em dinheiro não excederá três meses.",
                )
            ]

    class _StubRes:
        content = '{"resumo":"ok","citacoes_ids":[]}'
        provider = "stub"
        tokens_in = 1
        tokens_out = 1

    class _StubGw:
        async def complete_json(
            self, *, system_prompt: str, prompt_sha: str, user_payload: str
        ) -> _StubRes:
            del system_prompt, prompt_sha, user_payload
            return _StubRes()

    cases = (
        (
            "Exige-se fiador solidário e caução em dinheiro de três meses simultaneamente.",
            "dupla_garantia",
        ),
        (
            "O locatário deverá pagar fundo de reserva e reforma estrutural da fachada do "
            "condomínio.",
            "condominio_extra",
        ),
        (
            "O aluguel será reajustado trimestralmente pela variação do dólar e do salário mínimo.",
            "indexacao_proibida",
        ),
        (
            "Em caso de rescisão antecipada a multa será de seis aluguéis integrais sem "
            "proporcionalidade.",
            "multa_abusiva",
        ),
    )
    for text, expected_topic in cases:
        assert expected_topic in VALID_CLAUSE_TOPICS
        spy = _SpyRag()
        out = asyncio.run(
            run_audit_graph(
                inp=AuditGraphInput(
                    aluguel_cents=None,
                    indice=None,
                    multa_base_alugueis=None,
                    prazo_meses=None,
                    clausulas_texto=text,
                ),
                rag=spy,
                gateway=_StubGw(),
                sys_prompt="sys",
                prompt_sha="sha1",
                draft_prompt="draft",
                draft_prompt_sha="sha2",
                classifier=clf,
            )
        )
        assert out.triagem_risco.tema == expected_topic, f"{text} -> {out.triagem_risco}"
        expected_query = TOPIC_QUERIES[expected_topic]
        assert expected_query in spy.queries, f"Missing '{expected_query}' in {spy.queries}"


def test_classifier_rejects_unknown_labels(tmp_path: Path) -> None:
    import hashlib

    bad_model = tmp_path / "bad_labels.json"
    bad_sha = tmp_path / "bad_labels.sha256"
    payload = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    payload["labels"][0] = "rotulo_inexistente"
    raw = json.dumps(payload).encode("utf-8")
    bad_model.write_bytes(raw)
    bad_sha.write_text(hashlib.sha256(raw).hexdigest(), encoding="utf-8")
    with pytest.raises(ClassifierIntegrityError, match="Rótulos inválidos"):
        load_verified_clause_classifier(bad_model, bad_sha)
