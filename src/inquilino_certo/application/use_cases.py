"""Casos de uso da aplicação (orquestração fina com idempotência e UTC)."""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from inquilino_certo.application.ports import IndexProvider, SimulationRepository
from inquilino_certo.domain.atraso import calcular_atraso
from inquilino_certo.domain.models import (
    AtrasoResult,
    IndexName,
    MultaRescisaoResult,
    ReajusteResult,
    SimulationKind,
    SimulationRecord,
)
from inquilino_certo.domain.money import cents_to_decimal
from inquilino_certo.domain.multa_rescisao import calcular_multa_rescisao
from inquilino_certo.domain.reajuste import calcular_reajuste


def _json_default(obj: Any) -> str:
    if isinstance(obj, Decimal | date):
        return str(obj)
    raise TypeError(f"Tipo não serializável: {type(obj).__name__}")


def _to_json(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, default=_json_default)


def _now_utc_iso() -> str:
    return datetime.now(UTC).isoformat()


def _fmt_brl(cents: int) -> str:
    value = f"{cents_to_decimal(cents):,.2f}"
    return "R$ " + value.replace(",", "_").replace(".", ",").replace("_", ".")


def executar_reajuste(
    *,
    index_provider: IndexProvider,
    repo: SimulationRepository,
    aluguel_atual_cents: int,
    indice: IndexName,
    competencia_inicio: str,
    competencia_fim: str,
    valor_cobrado_cents: int | None,
    aplicar_deflacao: bool,
    idempotency_key: str | None = None,
    user_id: str | None = None,
) -> tuple[ReajusteResult, str]:
    snapshot = index_provider.get_snapshot()
    result = calcular_reajuste(
        snapshot=snapshot,
        aluguel_atual_cents=aluguel_atual_cents,
        indice=indice,
        competencia_inicio=competencia_inicio,
        competencia_fim=competencia_fim,
        valor_cobrado_cents=valor_cobrado_cents,
        aplicar_deflacao=aplicar_deflacao,
    )
    if idempotency_key is not None:
        existing = repo.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return result, existing.id

    if result.novo_aluguel_cents is not None:
        summary = (
            f"Reajuste {indice.value} ({competencia_inicio} a {competencia_fim}): "
            f"{_fmt_brl(aluguel_atual_cents)} -> {_fmt_brl(result.novo_aluguel_cents)}"
        )
    else:
        summary = f"Reajuste {indice.value} ({competencia_inicio} a {competencia_fim}): pendente"

    record = SimulationRecord(
        id=str(uuid.uuid4()),
        kind=SimulationKind.REAJUSTE,
        veredito=result.veredito,
        summary=summary,
        payload_json=_to_json(
            {
                "aluguel_atual_cents": aluguel_atual_cents,
                "indice": indice.value,
                "competencia_inicio": competencia_inicio,
                "competencia_fim": competencia_fim,
                "valor_cobrado_cents": valor_cobrado_cents,
                "aplicar_deflacao": aplicar_deflacao,
            }
        ),
        result_json=_to_json(asdict(result)),
        created_at_utc=_now_utc_iso(),
        idempotency_key=idempotency_key,
        user_id=user_id,
    )
    saved = repo.save(record)
    return result, saved.id


def executar_multa_rescisao(
    *,
    repo: SimulationRepository,
    aluguel_cents: int,
    multa_base_alugueis: Decimal,
    data_inicio_contrato: date,
    data_fim_contrato: date,
    data_saida: date,
    valor_cobrado_cents: int | None,
    isencao_transferencia_emprego: bool,
    idempotency_key: str | None = None,
    user_id: str | None = None,
) -> tuple[MultaRescisaoResult, str]:
    result = calcular_multa_rescisao(
        aluguel_cents=aluguel_cents,
        multa_base_alugueis=multa_base_alugueis,
        data_inicio_contrato=data_inicio_contrato,
        data_fim_contrato=data_fim_contrato,
        data_saida=data_saida,
        valor_cobrado_cents=valor_cobrado_cents,
        isencao_transferencia_emprego=isencao_transferencia_emprego,
    )
    if idempotency_key is not None:
        existing = repo.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return result, existing.id

    summary = (
        f"Multa rescisão ({result.dias_restantes}/{result.dias_totais} dias): "
        f"{_fmt_brl(result.multa_devida_cents)}"
    )
    record = SimulationRecord(
        id=str(uuid.uuid4()),
        kind=SimulationKind.MULTA_RESCISAO,
        veredito=result.veredito,
        summary=summary,
        payload_json=_to_json(
            {
                "aluguel_cents": aluguel_cents,
                "multa_base_alugueis": multa_base_alugueis,
                "data_inicio_contrato": data_inicio_contrato,
                "data_fim_contrato": data_fim_contrato,
                "data_saida": data_saida,
                "valor_cobrado_cents": valor_cobrado_cents,
                "isencao_transferencia_emprego": isencao_transferencia_emprego,
            }
        ),
        result_json=_to_json(asdict(result)),
        created_at_utc=_now_utc_iso(),
        idempotency_key=idempotency_key,
        user_id=user_id,
    )
    saved = repo.save(record)
    return result, saved.id


def executar_atraso(
    *,
    index_provider: IndexProvider,
    repo: SimulationRepository,
    valor_original_cents: int,
    data_vencimento: date,
    data_pagamento: date,
    multa_moratoria_percentual: Decimal,
    juros_mensal_percentual: Decimal,
    valor_cobrado_cents: int | None,
    indice_correcao: IndexName | None,
    idempotency_key: str | None = None,
    user_id: str | None = None,
) -> tuple[AtrasoResult, str]:
    snapshot = index_provider.get_snapshot() if indice_correcao is not None else None
    result = calcular_atraso(
        valor_original_cents=valor_original_cents,
        data_vencimento=data_vencimento,
        data_pagamento=data_pagamento,
        multa_moratoria_percentual=multa_moratoria_percentual,
        juros_mensal_percentual=juros_mensal_percentual,
        valor_cobrado_cents=valor_cobrado_cents,
        indice_correcao=indice_correcao,
        snapshot=snapshot,
    )
    if idempotency_key is not None:
        existing = repo.get_by_idempotency_key(idempotency_key)
        if existing is not None:
            return result, existing.id

    if result.total_devido_cents is not None:
        summary = f"Atraso ({result.dias_atraso} dias): {_fmt_brl(result.total_devido_cents)}"
    else:
        summary = f"Atraso ({result.dias_atraso} dias): pendente"

    record = SimulationRecord(
        id=str(uuid.uuid4()),
        kind=SimulationKind.ATRASO,
        veredito=result.veredito,
        summary=summary,
        payload_json=_to_json(
            {
                "valor_original_cents": valor_original_cents,
                "data_vencimento": data_vencimento,
                "data_pagamento": data_pagamento,
                "multa_moratoria_percentual": multa_moratoria_percentual,
                "juros_mensal_percentual": juros_mensal_percentual,
                "valor_cobrado_cents": valor_cobrado_cents,
                "indice_correcao": indice_correcao.value if indice_correcao else None,
            }
        ),
        result_json=_to_json(asdict(result)),
        created_at_utc=_now_utc_iso(),
        idempotency_key=idempotency_key,
        user_id=user_id,
    )
    saved = repo.save(record)
    return result, saved.id
