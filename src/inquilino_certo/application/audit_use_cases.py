"""Casos de uso de auditoria de contrato e vistoria (orquestração fina sem HTTP)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from inquilino_certo.application.audit_graph import (
    AIGatewayPort,
    AuditGraphInput,
    AuditGraphOutput,
    ClauseRiskClassifierPort,
    LegalRagPort,
    run_audit_graph,
)
from inquilino_certo.application.ports import SimulationRepository
from inquilino_certo.domain.models import IndexName, SimulationKind, SimulationRecord, Verdict
from inquilino_certo.domain.vistoria import (
    VistoriaItemResult,
    aggregate_vistoria_verdict,
    render_vistoria_markdown,
)


async def executar_auditoria_contrato(
    *,
    rag: LegalRagPort,
    gateway: AIGatewayPort,
    repo: SimulationRepository,
    sys_prompt: str,
    prompt_sha: str,
    draft_prompt: str,
    draft_prompt_sha: str,
    aluguel_cents: int | None,
    indice: IndexName | None,
    multa_base_alugueis: Decimal | None,
    prazo_meses: int | None,
    clausulas_texto: str,
    user_id: str | None,
    classifier: ClauseRiskClassifierPort | None = None,
    global_timeout_s: float = 50.0,
) -> tuple[str, AuditGraphOutput]:
    out = await run_audit_graph(
        inp=AuditGraphInput(
            aluguel_cents=aluguel_cents,
            indice=indice,
            multa_base_alugueis=multa_base_alugueis,
            prazo_meses=prazo_meses,
            clausulas_texto=clausulas_texto,
        ),
        rag=rag,
        gateway=gateway,
        sys_prompt=sys_prompt,
        prompt_sha=prompt_sha,
        draft_prompt=draft_prompt,
        draft_prompt_sha=draft_prompt_sha,
        classifier=classifier,
        global_timeout_s=global_timeout_s,
    )

    sim_id = str(uuid.uuid4())
    summary = (
        f"Auditoria de contrato: {len(out.achados)} verificação(ões), "
        f"{len(out.evidencias)} artigo(s)"
    )
    # Texto integral, minuta e PII NÃO são persistidos (minimização LGPD).
    repo.save(
        SimulationRecord(
            id=sim_id,
            kind=SimulationKind.AUDITORIA_CONTRATO,
            veredito=out.veredito,
            summary=summary,
            payload_json=json.dumps(
                {
                    "aluguel_cents": aluguel_cents,
                    "indice": indice.value if indice else None,
                    "prazo_meses": prazo_meses,
                },
                ensure_ascii=False,
            ),
            result_json=json.dumps({"veredito": out.veredito.value}, ensure_ascii=False),
            created_at_utc=datetime.now(UTC).isoformat(),
            idempotency_key=None,
            user_id=user_id,
        )
    )
    return sim_id, out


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
