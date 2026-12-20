"""Cálculo determinístico de multa proporcional de rescisão (Lei 8.245/91, art. 4º)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from inquilino_certo.domain.models import MultaRescisaoResult, Verdict
from inquilino_certo.domain.money import (
    cents_to_decimal,
    decimal_to_cents,
    ensure_non_negative_cents,
    ensure_positive_cents,
    format_brl,
)


def calcular_multa_rescisao(
    *,
    aluguel_cents: int,
    multa_base_alugueis: Decimal,
    data_inicio_contrato: date,
    data_fim_contrato: date,
    data_saida: date,
    valor_cobrado_cents: int | None,
    isencao_transferencia_emprego: bool,
) -> MultaRescisaoResult:
    ensure_positive_cents(aluguel_cents)
    if valor_cobrado_cents is not None:
        ensure_non_negative_cents(valor_cobrado_cents)
    if not isinstance(multa_base_alugueis, Decimal) or not multa_base_alugueis.is_finite():
        raise TypeError("Multa base deve ser Decimal finito.")
    if multa_base_alugueis < Decimal("0"):
        raise ValueError("Multa base não pode ser negativa.")
    if data_fim_contrato <= data_inicio_contrato:
        raise ValueError("Data final do contrato deve ser posterior à data de início.")
    if data_saida < data_inicio_contrato:
        raise ValueError("Data de saída não pode ser anterior ao início do contrato.")

    dias_totais = (data_fim_contrato - data_inicio_contrato).days
    dias_cumpridos = min((data_saida - data_inicio_contrato).days, dias_totais)
    dias_restantes = max((data_fim_contrato - data_saida).days, 0)

    aluguel_dec = cents_to_decimal(aluguel_cents)
    multa_base_cents = decimal_to_cents(aluguel_dec * multa_base_alugueis)
    observacoes: list[str] = []

    if isencao_transferencia_emprego:
        multa_devida_cents = 0
        observacoes.append(
            "Isenção prevista no art. 4º, parágrafo único, da Lei 8.245/91: exige "
            "comprovação da transferência pelo empregador e notificação prévia de 30 dias."
        )
    elif dias_restantes == 0:
        multa_devida_cents = 0
        observacoes.append("Prazo contratual integralmente cumprido; multa proporcional zerada.")
    else:
        proporcional = cents_to_decimal(multa_base_cents) * (
            Decimal(dias_restantes) / Decimal(dias_totais)
        )
        multa_devida_cents = decimal_to_cents(proporcional)
        observacoes.append(
            f"Proporcional em dias corridos: {dias_restantes} de {dias_totais} dias restantes."
        )

    if valor_cobrado_cents is None:
        veredito = Verdict.CONFERE
        diferenca_cents = None
    elif valor_cobrado_cents == multa_devida_cents:
        veredito = Verdict.CONFERE
        diferenca_cents = 0
        observacoes.append("Valor cobrado confere com a multa proporcional calculada.")
    else:
        veredito = Verdict.DIVERGE
        diferenca_cents = valor_cobrado_cents - multa_devida_cents
        sinal = "acima" if diferenca_cents > 0 else "abaixo"
        observacoes.append(
            f"Valor cobrado está {format_brl(abs(diferenca_cents))} {sinal} do calculado."
        )

    return MultaRescisaoResult(
        veredito=veredito,
        aluguel_cents=aluguel_cents,
        multa_base_cents=multa_base_cents,
        multa_devida_cents=multa_devida_cents,
        valor_cobrado_cents=valor_cobrado_cents,
        diferenca_cents=diferenca_cents,
        dias_totais=dias_totais,
        dias_cumpridos=dias_cumpridos,
        dias_restantes=dias_restantes,
        data_inicio_contrato=data_inicio_contrato,
        data_fim_contrato=data_fim_contrato,
        data_saida=data_saida,
        isencao_transferencia_emprego=isencao_transferencia_emprego,
        observacoes=tuple(observacoes),
    )
