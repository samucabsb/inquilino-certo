"""Casos de uso de auditoria de contrato e vistoria (orquestração fina sem HTTP)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Protocol

from inquilino_certo.application.ports import SimulationRepository
from inquilino_certo.domain.contract_audit import (
    AuditFinding,
    LegalArticle,
    audit_contract_deterministic,
    detect_prompt_injection,
    redact_pii,
)
from inquilino_certo.domain.models import IndexName, SimulationKind, SimulationRecord, Verdict
from inquilino_certo.domain.vistoria import (
    VistoriaItemResult,
    aggregate_vistoria_verdict,
    render_vistoria_markdown,
)


class LegalRagPort(Protocol):
    def search(self, query: str, *, top_k: int = 5) -> list[LegalArticle]: ...


class LLMCompletionResult(Protocol):
    @property
    def content(self) -> str: ...

    @property
    def provider(self) -> str: ...


class AIGatewayPort(Protocol):
    async def complete_json(
        self, *, system_prompt: str, prompt_sha: str, user_payload: str
    ) -> LLMCompletionResult: ...

    async def compare_images_json(
        self,
        *,
        system_prompt: str,
        prompt_sha: str,
        ambiente: str,
        observacao_usuario: str,
        entrada_bytes: bytes,
        saida_bytes: bytes,
        entrada_sha256: str,
        saida_sha256: str,
    ) -> LLMCompletionResult: ...


async def executar_auditoria_contrato(
    *,
    rag: LegalRagPort,
    gateway: AIGatewayPort,
    repo: SimulationRepository,
    sys_prompt: str,
    prompt_sha: str,
    aluguel_cents: int | None,
    indice: IndexName | None,
    multa_base_alugueis: Decimal | None,
    prazo_meses: int | None,
    clausulas_texto: str,
    user_id: str | None,
) -> tuple[
    str,
    Verdict,
    tuple[AuditFinding, ...],
    list[LegalArticle],
    str | None,
    list[str],
    str,
    bool,
    int,
    list[str],
]:
    redacted_text, pii_count = redact_pii(clausulas_texto)
    injection = detect_prompt_injection(redacted_text)
    overall, achados, queries = audit_contract_deterministic(
        aluguel_cents=aluguel_cents,
        indice=indice,
        multa_base_alugueis=multa_base_alugueis,
        prazo_meses=prazo_meses,
        clausulas_texto=redacted_text,
    )

    evidencias_map: dict[str, LegalArticle] = {}
    for q in queries or ("locacao aluguel multa",):
        for art in rag.search(q, top_k=2):
            evidencias_map[art.id] = art
    evidencias = list(evidencias_map.values())[:6]

    observacoes: list[str] = [
        "Auditoria informativa baseada em campos confirmados pelo usuário; não substitui advogado."
    ]
    if injection:
        observacoes.append(
            "Trecho com tentativa de instrução injetada foi isolado como dado não confiável."
        )

    resumo_ia: str | None = None
    citacoes_validadas_ids: list[str] = []
    allowed_ids = {a.id for a in evidencias}
    provider_usado = "deterministic_fallback"
    try:
        ev_block = "\n".join(f"- [{a.id}] {a.citacao}: {a.texto[:350]}" for a in evidencias)
        user_payload = (
            f"<evidencias_legais>\n{ev_block}\n</evidencias_legais>\n"
            f"<documento>\n{redacted_text[:3000]}\n</documento>\n"
            f"<veredito_deterministico>{overall.value}</veredito_deterministico>"
        )
        gw_res = await gateway.complete_json(
            system_prompt=sys_prompt,
            prompt_sha=prompt_sha,
            user_payload=user_payload,
        )
        provider_usado = gw_res.provider
        parsed = json.loads(gw_res.content)
        if isinstance(parsed, dict):
            if isinstance(parsed.get("resumo"), str):
                resumo_ia = parsed["resumo"][:1000]
            raw_cits = parsed.get("citacoes_ids")
            if isinstance(raw_cits, list):
                citacoes_validadas_ids = [
                    str(cid) for cid in raw_cits if isinstance(cid, str) and cid in allowed_ids
                ]
    except (RuntimeError, OSError, json.JSONDecodeError):
        observacoes.append(
            "Provedor de IA indisponível; auditoria entregue apenas com motor determinístico e RAG."
        )

    sim_id = str(uuid.uuid4())
    summary = f"Auditoria de contrato: {len(achados)} verificação(ões), {len(evidencias)} artigo(s)"
    # Texto integral do contrato NÃO é persistido (minimização LGPD).
    repo.save(
        SimulationRecord(
            id=sim_id,
            kind=SimulationKind.AUDITORIA_CONTRATO,
            veredito=overall,
            summary=summary,
            payload_json=json.dumps(
                {
                    "aluguel_cents": aluguel_cents,
                    "indice": indice.value if indice else None,
                    "prazo_meses": prazo_meses,
                },
                ensure_ascii=False,
            ),
            result_json=json.dumps({"veredito": overall.value}, ensure_ascii=False),
            created_at_utc=datetime.now(UTC).isoformat(),
            idempotency_key=None,
            user_id=user_id,
        )
    )
    return (
        sim_id,
        overall,
        achados,
        evidencias,
        resumo_ia,
        citacoes_validadas_ids,
        provider_usado,
        injection,
        pii_count,
        observacoes,
    )


def salvar_resumo_vistoria(
    *,
    repo: SimulationRepository,
    results: list[VistoriaItemResult],
    provider_usado: str,
    user_id: str | None,
) -> tuple[str, Verdict, str, str]:
    overall = aggregate_vistoria_verdict(results)
    now_utc = datetime.now(UTC).isoformat()
    relatorio_md = render_vistoria_markdown(
        generated_at_utc=now_utc,
        overall_verdict=overall,
        items=results,
        provider_usado=provider_usado,
    )
    sim_id = str(uuid.uuid4())
    # Zero bytes de imagem gravados no SQLite — apenas resumo e veredito.
    repo.save(
        SimulationRecord(
            id=sim_id,
            kind=SimulationKind.VISTORIA,
            veredito=overall,
            summary=f"Vistoria ({len(results)} par(es)): {overall.value}",
            payload_json=json.dumps({"pares": len(results)}, ensure_ascii=False),
            result_json=json.dumps({"veredito": overall.value}, ensure_ascii=False),
            created_at_utc=now_utc,
            idempotency_key=None,
            user_id=user_id,
        )
    )
    return sim_id, overall, now_utc, relatorio_md
