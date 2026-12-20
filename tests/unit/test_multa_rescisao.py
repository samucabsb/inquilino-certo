from datetime import date
from decimal import Decimal

import pytest

from inquilino_certo.domain.models import Verdict
from inquilino_certo.domain.multa_rescisao import calcular_multa_rescisao


def test_multa_proporcional_pro_rata_die() -> None:
    res = calcular_multa_rescisao(
        aluguel_cents=300000,
        multa_base_alugueis=Decimal("3"),
        data_inicio_contrato=date(2025, 1, 1),
        data_fim_contrato=date(2026, 1, 1),  # 365 dias
        data_saida=date(2025, 7, 2),  # 182 dias cumpridos, 183 restantes
        valor_cobrado_cents=None,
        isencao_transferencia_emprego=False,
    )
    # multa_base = 9000.00 -> 9000 * 183 / 365 = 4512.3287... -> 451233
    assert res.dias_totais == 365
    assert res.dias_restantes == 183
    assert res.multa_devida_cents == 451233
    assert res.veredito == Verdict.CONFERE


def test_multa_prazo_cumprido_eh_zero() -> None:
    res = calcular_multa_rescisao(
        aluguel_cents=300000,
        multa_base_alugueis=Decimal("3"),
        data_inicio_contrato=date(2024, 1, 1),
        data_fim_contrato=date(2025, 1, 1),
        data_saida=date(2025, 2, 10),
        valor_cobrado_cents=0,
        isencao_transferencia_emprego=False,
    )
    assert res.dias_restantes == 0
    assert res.multa_devida_cents == 0
    assert res.veredito == Verdict.CONFERE


def test_multa_isencao_transferencia_emprego() -> None:
    res = calcular_multa_rescisao(
        aluguel_cents=250000,
        multa_base_alugueis=Decimal("3"),
        data_inicio_contrato=date(2025, 1, 1),
        data_fim_contrato=date(2027, 7, 1),
        data_saida=date(2025, 6, 1),
        valor_cobrado_cents=500000,
        isencao_transferencia_emprego=True,
    )
    assert res.multa_devida_cents == 0
    assert res.veredito == Verdict.DIVERGE
    assert res.diferenca_cents == 500000
    assert any("30 dias" in obs for obs in res.observacoes)


def test_multa_datas_invalidas() -> None:
    with pytest.raises(ValueError):
        calcular_multa_rescisao(
            aluguel_cents=250000,
            multa_base_alugueis=Decimal("3"),
            data_inicio_contrato=date(2025, 1, 10),
            data_fim_contrato=date(2025, 1, 10),
            data_saida=date(2025, 1, 10),
            valor_cobrado_cents=None,
            isencao_transferencia_emprego=False,
        )
