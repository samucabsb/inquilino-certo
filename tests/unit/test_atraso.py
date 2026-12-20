from datetime import date
from decimal import Decimal

from inquilino_certo.domain.atraso import calcular_atraso
from inquilino_certo.domain.models import IndexName, IndexSnapshot, Verdict


def _snapshot(rates: dict[str, str]) -> IndexSnapshot:
    return IndexSnapshot(
        version="2026-11",
        fonte="Sintético teste",
        coletado_em_utc="2026-12-20T00:00:00Z",
        sha256="abc123",
        series={IndexName.IPCA: {k: Decimal(v) for k, v in rates.items()}},
    )


def test_sem_atraso_encargos_zero() -> None:
    res = calcular_atraso(
        valor_original_cents=200000,
        data_vencimento=date(2026, 5, 10),
        data_pagamento=date(2026, 5, 10),
        multa_moratoria_percentual=Decimal("10"),
        juros_mensal_percentual=Decimal("1"),
        valor_cobrado_cents=200000,
    )
    assert res.dias_atraso == 0
    assert res.multa_moratoria_cents == 0
    assert res.juros_cents == 0
    assert res.total_devido_cents == 200000
    assert res.veredito == Verdict.CONFERE


def test_atraso_15_dias_sem_correcao() -> None:
    res = calcular_atraso(
        valor_original_cents=200000,
        data_vencimento=date(2026, 5, 10),
        data_pagamento=date(2026, 5, 25),
        multa_moratoria_percentual=Decimal("10"),
        juros_mensal_percentual=Decimal("1"),
        valor_cobrado_cents=221000,
    )
    # multa 10% = 200.00; juros 1% * (15/30) = 0.5% = 10.00; total = 2210.00
    assert res.dias_atraso == 15
    assert res.multa_moratoria_cents == 20000
    assert res.juros_cents == 1000
    assert res.correcao_cents == 0
    assert res.total_devido_cents == 221000
    assert res.veredito == Verdict.CONFERE


def test_atraso_com_correcao_monetaria_snapshot() -> None:
    snap = _snapshot({"2026-01": "0.50", "2026-02": "0.50"})
    res = calcular_atraso(
        valor_original_cents=200000,
        data_vencimento=date(2026, 1, 5),
        data_pagamento=date(2026, 3, 5),  # 59 dias; meses completos: 2026-01, 2026-02
        multa_moratoria_percentual=Decimal("2"),
        juros_mensal_percentual=Decimal("1"),
        valor_cobrado_cents=None,
        indice_correcao=IndexName.IPCA,
        snapshot=snap,
    )
    assert res.veredito == Verdict.CONFERE
    assert res.correcao_cents == 2005  # (1.005 * 1.005 - 1) * 2000 = 20.05
    assert res.multa_moratoria_cents == 4040  # 2% sobre valor corrigido (2020.05)
    assert res.total_devido_cents is not None
    assert res.total_devido_cents > 200000


def test_atraso_com_correcao_sem_indice_retorna_insuficiente() -> None:
    snap = _snapshot({"2026-01": "0.50"})
    res = calcular_atraso(
        valor_original_cents=200000,
        data_vencimento=date(2026, 1, 5),
        data_pagamento=date(2026, 3, 5),
        multa_moratoria_percentual=Decimal("2"),
        juros_mensal_percentual=Decimal("1"),
        valor_cobrado_cents=None,
        indice_correcao=IndexName.IPCA,
        snapshot=snap,
    )
    assert res.veredito == Verdict.DADOS_INSUFICIENTES
    assert res.total_devido_cents is None
    assert "2026-02" in res.competencias_ausentes
