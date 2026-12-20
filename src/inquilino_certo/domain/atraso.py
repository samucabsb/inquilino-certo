"""Cálculo determinístico de multa moratória, juros simples e correção de atraso."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from inquilino_certo.domain.models import AtrasoResult, IndexName, IndexSnapshot, Verdict
from inquilino_certo.domain.money import (
    cents_to_decimal,
    decimal_to_cents,
    ensure_non_negative_cents,
    ensure_positive_cents,
    format_brl,
)

_HUNDRED = Decimal("100")
_ONE = Decimal("1")
_DAYS_PER_MONTH = Decimal("30")


def _full_months_between(start: date, end: date) -> tuple[str, ...]:
    """Competências mensais completas (YYYY-MM) iniciadas antes do mês de pagamento."""
    year, month = start.year, start.month
    end_key = (end.year, end.month)
    result: list[str] = []
    while (year, month) < end_key:
        result.append(f"{year:04d}-{month:02d}")
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1
        if len(result) > 120:
            raise ValueError("Janela máxima de atraso para correção é de 120 meses.")
    return tuple(result)


def calcular_atraso(
    *,
    valor_original_cents: int,
    data_vencimento: date,
    data_pagamento: date,
    multa_moratoria_percentual: Decimal,
    juros_mensal_percentual: Decimal,
    valor_cobrado_cents: int | None,
    indice_correcao: IndexName | None = None,
    snapshot: IndexSnapshot | None = None,
) -> AtrasoResult:
    ensure_positive_cents(valor_original_cents)
    if valor_cobrado_cents is not None:
        ensure_non_negative_cents(valor_cobrado_cents)
    for taxa in (multa_moratoria_percentual, juros_mensal_percentual):
        if not isinstance(taxa, Decimal) or not taxa.is_finite():
            raise TypeError("Taxas devem ser Decimal finito.")
        if taxa < Decimal("0"):
            raise ValueError("Taxas não podem ser negativas.")

    dias_atraso = max((data_pagamento - data_vencimento).days, 0)
    observacoes: list[str] = []

    if dias_atraso == 0:
        total = valor_original_cents
        if valor_cobrado_cents is None or valor_cobrado_cents == total:
            veredito = Verdict.CONFERE
            diff = 0 if valor_cobrado_cents is not None else None
        else:
            veredito = Verdict.DIVERGE
            diff = valor_cobrado_cents - total
        observacoes.append("Pagamento realizado até o vencimento; encargos zerados.")
        return AtrasoResult(
            veredito=veredito,
            valor_original_cents=valor_original_cents,
            dias_atraso=0,
            multa_moratoria_cents=0,
            juros_cents=0,
            correcao_cents=0,
            total_devido_cents=total,
            valor_cobrado_cents=valor_cobrado_cents,
            diferenca_cents=diff,
            indice_correcao=indice_correcao,
            competencias_ausentes=(),
            observacoes=tuple(observacoes),
        )

    valor_dec = cents_to_decimal(valor_original_cents)
    correcao_cents = 0

    if indice_correcao is not None:
        if snapshot is None:
            return AtrasoResult(
                veredito=Verdict.DADOS_INSUFICIENTES,
                valor_original_cents=valor_original_cents,
                dias_atraso=dias_atraso,
                multa_moratoria_cents=0,
                juros_cents=0,
                correcao_cents=None,
                total_devido_cents=None,
                valor_cobrado_cents=valor_cobrado_cents,
                diferenca_cents=None,
                indice_correcao=indice_correcao,
                competencias_ausentes=(),
                observacoes=("Snapshot de índices indisponível para correção monetária.",),
            )
        meses = _full_months_between(data_vencimento, data_pagamento)
        serie = snapshot.series.get(indice_correcao, {})
        ausentes = tuple(m for m in meses if m not in serie)
        if ausentes:
            return AtrasoResult(
                veredito=Verdict.DADOS_INSUFICIENTES,
                valor_original_cents=valor_original_cents,
                dias_atraso=dias_atraso,
                multa_moratoria_cents=0,
                juros_cents=0,
                correcao_cents=None,
                total_devido_cents=None,
                valor_cobrado_cents=valor_cobrado_cents,
                diferenca_cents=None,
                indice_correcao=indice_correcao,
                competencias_ausentes=ausentes,
                observacoes=(
                    "Snapshot não possui todos os meses completos exigidos para correção.",
                ),
            )
        fator = _ONE
        for m in meses:
            fator = fator * (_ONE + (serie[m] / _HUNDRED))
        if fator > _ONE:
            correcao_cents = decimal_to_cents(valor_dec * (fator - _ONE))
            observacoes.append(
                f"Correção monetária ({indice_correcao}) aplicada em {len(meses)} mês(es)."
            )

    base_corrigida = cents_to_decimal(valor_original_cents + correcao_cents)
    multa_cents = decimal_to_cents(base_corrigida * (multa_moratoria_percentual / _HUNDRED))
    juros_cents = decimal_to_cents(
        base_corrigida
        * (juros_mensal_percentual / _HUNDRED)
        * (Decimal(dias_atraso) / _DAYS_PER_MONTH)
    )
    total_devido = valor_original_cents + correcao_cents + multa_cents + juros_cents

    observacoes.append(
        f"Juros simples pro-rata die ({juros_mensal_percentual}% a.m.) por {dias_atraso} dia(s)."
    )
    if multa_moratoria_percentual > Decimal("2"):
        observacoes.append(
            "Nota informativa: contratos locatícios costumam prever multa de até 10%; "
            "percentuais elevados podem ser analisados conforme caso concreto."
        )

    if valor_cobrado_cents is None:
        veredito = Verdict.CONFERE
        diferenca_cents = None
    elif valor_cobrado_cents == total_devido:
        veredito = Verdict.CONFERE
        diferenca_cents = 0
        observacoes.append("Valor cobrado confere com os encargos calculados.")
    else:
        veredito = Verdict.DIVERGE
        diferenca_cents = valor_cobrado_cents - total_devido
        sinal = "acima" if diferenca_cents > 0 else "abaixo"
        observacoes.append(
            f"Valor cobrado está {format_brl(abs(diferenca_cents))} {sinal} do calculado."
        )

    return AtrasoResult(
        veredito=veredito,
        valor_original_cents=valor_original_cents,
        dias_atraso=dias_atraso,
        multa_moratoria_cents=multa_cents,
        juros_cents=juros_cents,
        correcao_cents=correcao_cents,
        total_devido_cents=total_devido,
        valor_cobrado_cents=valor_cobrado_cents,
        diferenca_cents=diferenca_cents,
        indice_correcao=indice_correcao,
        competencias_ausentes=(),
        observacoes=tuple(observacoes),
    )
