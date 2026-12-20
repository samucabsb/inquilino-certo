"""Cálculo determinístico de reajuste anual de aluguel (Lei 8.245/91, arts. 17-18)."""

from __future__ import annotations

import re
from decimal import Decimal

from inquilino_certo.domain.models import (
    IndexName,
    IndexSnapshot,
    ReajusteLinhaMensal,
    ReajusteResult,
    Verdict,
)
from inquilino_certo.domain.money import (
    cents_to_decimal,
    decimal_to_cents,
    ensure_non_negative_cents,
    ensure_positive_cents,
    format_brl,
    round_decimal_4,
)

_COMPETENCIA_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_HUNDRED = Decimal("100")
_ONE = Decimal("1")


def iter_competencias(inicio: str, fim: str) -> tuple[str, ...]:
    """Gera competências inclusivas YYYY-MM entre início e fim."""
    if not _COMPETENCIA_RE.match(inicio) or not _COMPETENCIA_RE.match(fim):
        raise ValueError("Competência deve estar no formato YYYY-MM.")
    y1, m1 = (int(p) for p in inicio.split("-"))
    y2, m2 = (int(p) for p in fim.split("-"))
    if (y2, m2) < (y1, m1):
        raise ValueError("Competência final deve ser igual ou posterior à inicial.")

    meses: list[str] = []
    y, m = y1, m1
    while (y, m) <= (y2, m2):
        meses.append(f"{y:04d}-{m:02d}")
        if m == 12:
            y += 1
            m = 1
        else:
            m += 1
        if len(meses) > 120:
            raise ValueError("Janela máxima de cálculo é de 120 meses.")
    return tuple(meses)


def calcular_reajuste(
    *,
    snapshot: IndexSnapshot,
    aluguel_atual_cents: int,
    indice: IndexName,
    competencia_inicio: str,
    competencia_fim: str,
    valor_cobrado_cents: int | None,
    aplicar_deflacao: bool,
) -> ReajusteResult:
    ensure_positive_cents(aluguel_atual_cents)
    if valor_cobrado_cents is not None:
        ensure_non_negative_cents(valor_cobrado_cents)

    competencias = iter_competencias(competencia_inicio, competencia_fim)
    serie = snapshot.series.get(indice, {})
    ausentes = tuple(comp for comp in competencias if comp not in serie)

    if ausentes:
        return ReajusteResult(
            veredito=Verdict.DADOS_INSUFICIENTES,
            indice=indice,
            snapshot_version=snapshot.version,
            snapshot_sha256=snapshot.sha256,
            aluguel_atual_cents=aluguel_atual_cents,
            novo_aluguel_cents=None,
            valor_cobrado_cents=valor_cobrado_cents,
            diferenca_cents=None,
            fator_acumulado=None,
            variacao_acumulada_percentual=None,
            aplicou_deflacao=False,
            memoria_mensal=(),
            competencias_ausentes=ausentes,
            observacoes=(
                f"Snapshot {snapshot.version} não contém {len(ausentes)} competência(s). "
                "O sistema não estima nem interpola índices ausentes.",
            ),
        )

    fator = _ONE
    linhas: list[ReajusteLinhaMensal] = []
    for comp in competencias:
        taxa = serie[comp]
        fator = fator * (_ONE + (taxa / _HUNDRED))
        linhas.append(
            ReajusteLinhaMensal(
                competencia=comp,
                variacao_percentual=taxa,
                fator_acumulado=round_decimal_4(fator),
            )
        )

    observacoes: list[str] = []
    aplicou_deflacao = False
    if fator < _ONE:
        if aplicar_deflacao:
            aplicou_deflacao = True
            observacoes.append(
                "Variação acumulada negativa (deflação) aplicada conforme parâmetro informado."
            )
        else:
            fator = _ONE
            observacoes.append(
                "Variação acumulada negativa mantida em 0,00% (piso zero selecionado)."
            )

    if len(competencias) != 12:
        observacoes.append(
            f"Janela informada tem {len(competencias)} mês(es); reajustes anuais usuais usam 12."
        )

    novo_aluguel_cents = decimal_to_cents(cents_to_decimal(aluguel_atual_cents) * fator)
    variacao_pct = round_decimal_4((fator - _ONE) * _HUNDRED)

    if valor_cobrado_cents is None:
        veredito = Verdict.CONFERE
        diferenca_cents = None
        observacoes.append("Cálculo informativo pronto para comparar com o boleto cobrado.")
    elif valor_cobrado_cents == novo_aluguel_cents:
        veredito = Verdict.CONFERE
        diferenca_cents = 0
        observacoes.append("Valor cobrado confere com o cálculo determinístico.")
    else:
        veredito = Verdict.DIVERGE
        diferenca_cents = valor_cobrado_cents - novo_aluguel_cents
        sinal = "acima" if diferenca_cents > 0 else "abaixo"
        observacoes.append(
            f"Valor cobrado está {format_brl(abs(diferenca_cents))} {sinal} do calculado."
        )

    return ReajusteResult(
        veredito=veredito,
        indice=indice,
        snapshot_version=snapshot.version,
        snapshot_sha256=snapshot.sha256,
        aluguel_atual_cents=aluguel_atual_cents,
        novo_aluguel_cents=novo_aluguel_cents,
        valor_cobrado_cents=valor_cobrado_cents,
        diferenca_cents=diferenca_cents,
        fator_acumulado=round_decimal_4(fator),
        variacao_acumulada_percentual=variacao_pct,
        aplicou_deflacao=aplicou_deflacao,
        memoria_mensal=tuple(linhas),
        competencias_ausentes=(),
        observacoes=tuple(observacoes),
    )
