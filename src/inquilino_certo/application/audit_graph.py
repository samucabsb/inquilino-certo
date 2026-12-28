"""Grafo multiagente tipado (4 nós, paralelismo asyncio.gather, OTel, fallback)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable

from opentelemetry import trace

from inquilino_certo.application.audit_types import (
    TOPIC_QUERIES,
    AgentStepTrace,
    AIGatewayPort,
    AuditGraphInput,
    AuditGraphOutput,
    ClauseRiskClassifierPort,
    ClauseRiskTopic,
    HeuristicRiskClassifier,
    LegalRagPort,
    RiskTriageResult,
)
from inquilino_certo.domain.contract_audit import (
    AuditFinding,
    LegalArticle,
    audit_contract_deterministic,
    build_deterministic_draft_notice,
    detect_prompt_injection,
    enforce_neutral_language,
    redact_pii,
)
from inquilino_certo.domain.models import Verdict

__all__ = [
    "AgentStepTrace",
    "AIGatewayPort",
    "AuditGraphInput",
    "AuditGraphOutput",
    "ClauseRiskClassifierPort",
    "HeuristicRiskClassifier",
    "LegalRagPort",
    "RiskTriageResult",
    "run_audit_graph",
]

_tracer = trace.get_tracer("inquilino_certo.audit_graph")


def _derive_initial_queries(inp: AuditGraphInput, tema: ClauseRiskTopic) -> tuple[str, ...]:
    queries: list[str] = []
    if inp.aluguel_cents is not None and inp.prazo_meses is not None:
        queries.append("aluguel moeda estrangeira art 17")
    if inp.multa_base_alugueis is not None:
        queries.append("multa proporcional rescisao transferencia")
    if inp.indice is not None:
        queries.append("reajuste aluguel novo valor")
    if tema in TOPIC_QUERIES:
        queries.append(TOPIC_QUERIES[tema])
    return tuple(dict.fromkeys(queries or ["locacao aluguel multa"]))


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)


async def run_audit_graph(
    *,
    inp: AuditGraphInput,
    rag: LegalRagPort,
    gateway: AIGatewayPort,
    sys_prompt: str,
    prompt_sha: str,
    draft_prompt: str,
    draft_prompt_sha: str,
    classifier: ClauseRiskClassifierPort | None = None,
    max_steps: int = 6,
    global_timeout_s: float = 50.0,
    financial_hook: Callable[[], Awaitable[None]] | None = None,
) -> AuditGraphOutput:
    """Executa grafo multiagente de 4 nós com paralelismo, orçamento e degradação graciosa."""
    deadline = time.monotonic() + max(0.01, global_timeout_s)
    clf = classifier or HeuristicRiskClassifier()
    steps: list[AgentStepTrace] = []
    observacoes: list[str] = [
        "Auditoria informativa baseada em campos confirmados pelo usuário; não substitui advogado."
    ]

    # Nó 1: Triador & Guardrail (PII + injection + fast-path ML/heurístico)
    t0 = time.perf_counter()
    with _tracer.start_as_current_span("agent.triador_guardrail"):
        redacted_text, pii_count = redact_pii(inp.clausulas_texto)
        injection = detect_prompt_injection(redacted_text)
        triagem = clf.classify(redacted_text)
        if injection:
            observacoes.append(
                "Trecho com tentativa de instrução injetada foi isolado como dado não confiável."
            )
    steps.append(
        AgentStepTrace(
            agente="triador_guardrail",
            status="flagged" if injection else "ok",
            duration_ms=_ms(t0),
            tokens_in=0,
            tokens_out=0,
            nota=f"tema={triagem.tema}; pii_mascarados={pii_count}; injection={injection}",
        )
    )

    # Nós 2a e 2b em PARALELO via asyncio.gather (RAG híbrido + motor financeiro Decimal)
    init_queries = _derive_initial_queries(inp, triagem.tema)

    async def _run_rag_node() -> tuple[list[LegalArticle], AgentStepTrace]:
        ts = time.perf_counter()
        with _tracer.start_as_current_span("agent.pesquisador_legal"):
            try:
                batches = await asyncio.gather(
                    *(asyncio.to_thread(rag.search, q, top_k=2) for q in init_queries)
                )
                found: dict[str, LegalArticle] = {}
                for batch in batches:
                    for art in batch:
                        found[art.id] = art
                ev = list(found.values())[:6]
                return ev, AgentStepTrace(
                    "pesquisador_legal",
                    "ok",
                    _ms(ts),
                    0,
                    0,
                    f"consultas={len(init_queries)}; evidencias={len(ev)}",
                )
            except (RuntimeError, OSError):
                return [], AgentStepTrace(
                    "pesquisador_legal", "error", _ms(ts), 0, 0, "falha isolada no índice RAG"
                )

    async def _run_fin_node() -> tuple[
        tuple[Verdict, tuple[AuditFinding, ...], tuple[str, ...]], AgentStepTrace
    ]:
        ts = time.perf_counter()
        with _tracer.start_as_current_span("agent.agente_financeiro"):
            if financial_hook is not None:
                await financial_hook()
            res = await asyncio.to_thread(
                audit_contract_deterministic,
                aluguel_cents=inp.aluguel_cents,
                indice=inp.indice,
                multa_base_alugueis=inp.multa_base_alugueis,
                prazo_meses=inp.prazo_meses,
                clausulas_texto=redacted_text,
            )
        return res, AgentStepTrace(
            "agente_financeiro",
            "ok",
            _ms(ts),
            0,
            0,
            f"veredito={res[0].value}; achados={len(res[1])}",
        )

    (evidencias, rag_step), ((overall, achados, fin_queries), fin_step) = await asyncio.gather(
        _run_rag_node(), _run_fin_node()
    )
    extra_q = [q for q in dict.fromkeys(fin_queries) if q not in init_queries][:3]
    if extra_q and rag_step.status == "ok":
        try:
            extra_batches = await asyncio.gather(
                *(asyncio.to_thread(rag.search, q, top_k=2) for q in extra_q)
            )
            merged_ev = {a.id: a for a in evidencias}
            for batch in extra_batches:
                for art in batch:
                    merged_ev.setdefault(art.id, art)
            evidencias = list(merged_ev.values())[:6]
        except (RuntimeError, OSError):
            observacoes.append("Busca complementar financeira indisponível; mantendo RAG inicial.")
    steps.extend((rag_step, fin_step))

    # Nó 3: Redator Neutro (chamada única, prefixo estático→variável, minuta só em Diverge)
    resumo_ia: str | None = None
    minuta_raw: str | None = None
    raw_cits: list[str] = []
    provider_usado = "deterministic_fallback"
    remaining_s = deadline - time.monotonic()
    t3 = time.perf_counter()
    with _tracer.start_as_current_span("agent.redator_neutro"):
        if len(steps) + 1 >= max_steps:
            steps.append(
                AgentStepTrace("redator_neutro", "budget_exhausted", _ms(t3), 0, 0, "teto passos")
            )
            observacoes.append("Orçamento de passos atingido; usando fallback determinístico.")
        elif remaining_s <= 0.01:
            steps.append(AgentStepTrace("redator_neutro", "fallback", _ms(t3), 0, 0, "timeout"))
            observacoes.append("Timeout global atingido; usando fallback determinístico.")
        else:
            use_draft = overall == Verdict.DIVERGE
            ev_block = "\n".join(f"- [{a.id}] {a.citacao}: {a.texto[:320]}" for a in evidencias)
            user_payload = (
                f"<evidencias_legais>\n{ev_block}\n</evidencias_legais>\n"
                f"<documento>\n{redacted_text[:3000]}\n</documento>\n"
                f"<veredito_deterministico>{overall.value}</veredito_deterministico>"
            )
            try:
                gw_res = await asyncio.wait_for(
                    gateway.complete_json(
                        system_prompt=draft_prompt if use_draft else sys_prompt,
                        prompt_sha=draft_prompt_sha if use_draft else prompt_sha,
                        user_payload=user_payload,
                    ),
                    timeout=remaining_s,
                )
                provider_usado = gw_res.provider
                parsed = json.loads(gw_res.content)
                if isinstance(parsed, dict):
                    if isinstance(parsed.get("resumo"), str):
                        resumo_ia = parsed["resumo"][:1000]
                    if use_draft and isinstance(parsed.get("minuta_notificacao"), str):
                        minuta_raw = parsed["minuta_notificacao"][:2500]
                    if isinstance(parsed.get("citacoes_ids"), list):
                        raw_cits = [c for c in parsed["citacoes_ids"] if isinstance(c, str)]
                steps.append(
                    AgentStepTrace(
                        "redator_neutro",
                        "ok",
                        _ms(t3),
                        gw_res.tokens_in,
                        gw_res.tokens_out,
                        f"provider={provider_usado}; minuta={use_draft}",
                    )
                )
            except (TimeoutError, RuntimeError, OSError, json.JSONDecodeError):
                observacoes.append(
                    "IA indisponível; auditoria entregue com motor determinístico e RAG."
                )
                steps.append(
                    AgentStepTrace("redator_neutro", "fallback", _ms(t3), 0, 0, "fallback seguro")
                )

    if overall == Verdict.DIVERGE and not minuta_raw:
        minuta_raw = build_deterministic_draft_notice(achados, tuple(evidencias))

    # Nó 4: Validador de Citações & Neutralidade (allowlist 100% + anti-causa-ganha)
    t4 = time.perf_counter()
    with _tracer.start_as_current_span("agent.validador_neutralidade"):
        allowed_ids = {a.id for a in evidencias}
        citacoes_validadas = [cid for cid in raw_cits if cid in allowed_ids]
        citacoes_bloqueadas = len(raw_cits) - len(citacoes_validadas)
        neutral_blocked = False
        if resumo_ia is not None:
            resumo_ia, b1 = enforce_neutral_language(resumo_ia)
            neutral_blocked = neutral_blocked or b1
        minuta_final: str | None = None
        if overall == Verdict.DIVERGE and minuta_raw is not None:
            minuta_final, b2 = enforce_neutral_language(minuta_raw)
            neutral_blocked = neutral_blocked or b2
        if neutral_blocked:
            observacoes.append(
                "Filtro de neutralidade bloqueou expressão incompatível com parecer informativo."
            )
    steps.append(
        AgentStepTrace(
            "validador_neutralidade",
            "filtered" if (citacoes_bloqueadas or neutral_blocked) else "ok",
            _ms(t4),
            0,
            0,
            f"citacoes_ia_validadas={len(citacoes_validadas)}; "
            f"citacoes_bloqueadas={citacoes_bloqueadas}; "
            f"filtro_neutralidade={'ajustado' if neutral_blocked else 'ok'}",
        )
    )

    return AuditGraphOutput(
        veredito=overall,
        achados=achados,
        evidencias=evidencias,
        resumo_ia=resumo_ia,
        citacoes_validadas_ids=citacoes_validadas,
        citacoes_bloqueadas=citacoes_bloqueadas,
        minuta_notificacao=minuta_final,
        provider_usado=provider_usado,
        prompt_injection_detectado=injection,
        pii_mascarados=pii_count,
        observacoes=observacoes,
        triagem_risco=triagem,
        steps=steps,
    )
