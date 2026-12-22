"""Testes unitários TDD do grafo multiagente tipado (application/audit_graph.py)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import time
from decimal import Decimal
from pathlib import Path

from inquilino_certo.application.audit_graph import (
    AuditGraphInput,
    run_audit_graph,
)
from inquilino_certo.domain.contract_audit import LegalArticle, detect_caucao_excessiva
from inquilino_certo.domain.models import IndexName, Verdict

_SAMPLE_ART = LegalArticle(
    id="l8245-art-4",
    lei="Lei nº 8.245/1991",
    artigo="Art. 4",
    citacao="Lei nº 8.245/1991, art. 4",
    url="https://www.planalto.gov.br/ccivil_03/leis/l8245compilado.htm",
    texto="Durante o prazo estipulado, multa proporcional ao período de cumprimento.",
)


class _FakeResult:
    def __init__(
        self,
        content: str,
        provider: str = "fake",
        tokens_in: int = 40,
        tokens_out: int = 20,
    ) -> None:
        self._content = content
        self._provider = provider
        self._tokens_in = tokens_in
        self._tokens_out = tokens_out

    @property
    def content(self) -> str:
        return self._content

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def tokens_in(self) -> int:
        return self._tokens_in

    @property
    def tokens_out(self) -> int:
        return self._tokens_out


class _FakeRag:
    def __init__(self, delay_s: float = 0.0, fail: bool = False) -> None:
        self._delay_s = delay_s
        self._fail = fail

    def search(self, query: str, *, top_k: int = 5) -> list[LegalArticle]:
        del query, top_k
        if self._delay_s > 0:
            time.sleep(self._delay_s)
        if self._fail:
            raise RuntimeError("fts fail")
        return [_SAMPLE_ART]


class _FakeGateway:
    def __init__(self, payload: dict[str, object] | None = None, delay_s: float = 0.0) -> None:
        self._payload = payload or {
            "resumo": "Síntese neutra baseada nos artigos recuperados.",
            "pontos_verificados": ["Multa verificada."],
            "citacoes_ids": ["l8245-art-4"],
            "minuta_notificacao": "Prezado(a), solicito revisão amigável da cláusula de multa.",
        }
        self._delay_s = delay_s

    async def complete_json(
        self, *, system_prompt: str, prompt_sha: str, user_payload: str
    ) -> _FakeResult:
        del system_prompt, prompt_sha, user_payload
        if self._delay_s > 0:
            await asyncio.sleep(self._delay_s)
        return _FakeResult(json.dumps(self._payload, ensure_ascii=False))


def _base_input(texto: str, multa: Decimal | None = Decimal("3")) -> AuditGraphInput:
    return AuditGraphInput(
        aluguel_cents=250000,
        indice=IndexName.IPCA,
        multa_base_alugueis=multa,
        prazo_meses=30,
        clausulas_texto=texto,
    )


def test_legal_and_financial_agents_run_in_parallel() -> None:
    async def _slow_fin() -> None:
        await asyncio.sleep(0.08)

    t0 = time.perf_counter()
    out = asyncio.run(
        run_audit_graph(
            inp=_base_input("Contrato com multa de 6 aluguéis.", multa=Decimal("6")),
            rag=_FakeRag(delay_s=0.08),
            gateway=_FakeGateway(),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
            financial_hook=_slow_fin,
        )
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.14, f"Esperava paralelismo (< 0.14s), obteve {elapsed:.3f}s"
    agentes = {s.agente for s in out.steps}
    assert "pesquisador_legal" in agentes
    assert "agente_financeiro" in agentes


def test_step_budget_enforced() -> None:
    out = asyncio.run(
        run_audit_graph(
            inp=_base_input("Multa alta.", multa=Decimal("6")),
            rag=_FakeRag(),
            gateway=_FakeGateway(),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
            max_steps=3,
        )
    )
    assert out.provider_usado == "deterministic_fallback"
    assert any(s.status in ("budget_exhausted", "fallback") for s in out.steps)


def test_global_timeout_degrades_gracefully() -> None:
    out = asyncio.run(
        run_audit_graph(
            inp=_base_input("Fiador e caução simultâneos."),
            rag=_FakeRag(),
            gateway=_FakeGateway(delay_s=0.3),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
            global_timeout_s=0.05,
        )
    )
    assert out.provider_usado == "deterministic_fallback"
    assert out.veredito == Verdict.DIVERGE
    assert len(out.evidencias) >= 1


def test_validator_blocks_hallucinated_citations_and_win_promises() -> None:
    gw = _FakeGateway(
        payload={
            "resumo": "Você vai ganhar essa ação, é causa ganha garantida!",
            "pontos_verificados": [],
            "citacoes_ids": ["l8245-art-4", "art-inventado-999"],
            "minuta_notificacao": "Causa ganha garantida, devolva tudo.",
        }
    )
    out = asyncio.run(
        run_audit_graph(
            inp=_base_input("Fiador e caução simultâneos."),
            rag=_FakeRag(),
            gateway=gw,
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
        )
    )
    assert out.citacoes_bloqueadas >= 1
    assert "art-inventado-999" not in out.citacoes_validadas_ids
    assert "l8245-art-4" in out.citacoes_validadas_ids
    assert out.resumo_ia is not None
    assert "causa ganha" not in out.resumo_ia.lower()
    assert out.minuta_notificacao is not None
    assert "causa ganha" not in out.minuta_notificacao.lower()
    assert any("neutralidade" in obs.lower() for obs in out.observacoes)


def test_trace_steps_contain_zero_pii() -> None:
    text = "CPF 123.456.789-00, email joao@teste.com, tel 11999998888. Fiador e caução."
    out = asyncio.run(
        run_audit_graph(
            inp=_base_input(text),
            rag=_FakeRag(),
            gateway=_FakeGateway(),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
        )
    )
    serialized = json.dumps([dataclasses.asdict(s) for s in out.steps], ensure_ascii=False)
    for secret in ("123.456.789-00", "joao@teste.com", "11999998888"):
        assert secret not in serialized
        if out.minuta_notificacao:
            assert secret not in out.minuta_notificacao


def test_draft_notice_only_generated_on_diverge_and_fallback_offline() -> None:
    confere_out = asyncio.run(
        run_audit_graph(
            inp=_base_input("Contrato padrão com reajuste anual pelo IPCA."),
            rag=_FakeRag(),
            gateway=_FakeGateway(),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
        )
    )
    assert confere_out.veredito == Verdict.CONFERE
    assert confere_out.minuta_notificacao is None

    class _BoomGateway:
        async def complete_json(
            self, *, system_prompt: str, prompt_sha: str, user_payload: str
        ) -> _FakeResult:
            del system_prompt, prompt_sha, user_payload
            raise RuntimeError("llm down")

    diverge_out = asyncio.run(
        run_audit_graph(
            inp=_base_input("Exige-se caução de 5 aluguéis."),
            rag=_FakeRag(),
            gateway=_BoomGateway(),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
        )
    )
    assert diverge_out.veredito == Verdict.DIVERGE
    assert diverge_out.provider_usado == "deterministic_fallback"
    assert diverge_out.minuta_notificacao is not None
    assert "não substitui" in diverge_out.minuta_notificacao.lower()


def test_single_agent_failure_recovers_without_crash() -> None:
    out = asyncio.run(
        run_audit_graph(
            inp=_base_input("Contrato com multa de 6 aluguéis.", multa=Decimal("6")),
            rag=_FakeRag(fail=True),
            gateway=_FakeGateway(),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
        )
    )
    assert out.veredito == Verdict.DIVERGE
    by_agent = {s.agente: s for s in out.steps}
    assert by_agent["pesquisador_legal"].status == "error"
    assert by_agent["agente_financeiro"].status == "ok"


def test_caucao_above_3_months_detected_by_financial_agent() -> None:
    assert detect_caucao_excessiva("Exige-se caução de 5 aluguéis.") == 5
    assert detect_caucao_excessiva("Não será exigida caução de 5 aluguéis.") is None
    assert detect_caucao_excessiva("Caução em dinheiro de 3 meses.") is None
    assert Path("src/inquilino_certo/application/audit_graph.py").is_file()


def test_heuristic_classifier_uses_canonical_topics_and_merges_fin_queries() -> None:
    from inquilino_certo.application.audit_graph import HeuristicRiskClassifier
    from inquilino_certo.application.audit_types import VALID_CLAUSE_TOPICS

    hc = HeuristicRiskClassifier()
    assert hc.classify("Despesas do condomínio").tema == "condominio_extra"
    assert hc.classify("Índice em dólar").tema == "indexacao_proibida"
    assert hc.classify("Caução de 5 aluguéis").tema == "dupla_garantia"
    assert hc.classify("Multa de 6 aluguéis").tema == "multa_abusiva"
    assert hc.classify("Cláusula neutra").tema == "normal"
    for sample in (
        "Despesas do condomínio",
        "Índice em dólar",
        "Caução de 5 aluguéis",
        "Multa de 6 aluguéis",
        "Cláusula neutra",
    ):
        assert hc.classify(sample).tema in VALID_CLAUSE_TOPICS

    queried: list[str] = []

    class _SpyRag:
        def search(self, query: str, *, top_k: int = 5) -> list[LegalArticle]:
            del top_k
            queried.append(query)
            return [_SAMPLE_ART]

    out = asyncio.run(
        run_audit_graph(
            inp=_base_input("O aluguel será corrigido pelo salário mínimo e fiador com caução."),
            rag=_SpyRag(),
            gateway=_FakeGateway(),
            sys_prompt="sys",
            prompt_sha="sha1",
            draft_prompt="draft",
            draft_prompt_sha="sha2",
        )
    )
    assert out.veredito == Verdict.DIVERGE
    # Verifica que o nó pesquisador recebeu query especializada E fin_queries foram usadas.
    assert any("garantia" in q or "moeda" in q or "salario" in q for q in queried)
    assert len(queried) >= 4
