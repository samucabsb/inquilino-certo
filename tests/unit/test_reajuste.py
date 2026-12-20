from decimal import Decimal

from inquilino_certo.domain.models import IndexName, IndexSnapshot, Verdict
from inquilino_certo.domain.reajuste import calcular_reajuste


def _snapshot(rates: dict[str, str]) -> IndexSnapshot:
    return IndexSnapshot(
        version="2026-11",
        fonte="Sintético teste",
        coletado_em_utc="2026-12-20T00:00:00Z",
        sha256="abc123",
        series={IndexName.IPCA: {k: Decimal(v) for k, v in rates.items()}},
    )


def test_reajuste_composto_12_meses_confere() -> None:
    rates = {f"2025-{m:02d}": "0.50" for m in range(1, 13)}
    snap = _snapshot(rates)
    res = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=250000,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim="2025-12",
        valor_cobrado_cents=265419,
        aplicar_deflacao=True,
    )
    # (1.005)^12 = 1.06167781186... -> 2500.00 * 1.06167781186 = 2654.1945 -> 2654.19
    assert res.novo_aluguel_cents == 265419
    assert res.veredito == Verdict.CONFERE
    assert res.diferenca_cents == 0
    assert len(res.memoria_mensal) == 12


def test_reajuste_diverge_quando_cobrado_acima() -> None:
    rates = {f"2025-{m:02d}": "0.50" for m in range(1, 13)}
    snap = _snapshot(rates)
    res = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=250000,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim="2025-12",
        valor_cobrado_cents=270000,
        aplicar_deflacao=True,
    )
    assert res.veredito == Verdict.DIVERGE
    assert res.diferenca_cents == 4581


def test_reajuste_deflacao_respeita_flag_piso_zero() -> None:
    rates = {f"2025-{m:02d}": "-0.20" for m in range(1, 13)}
    snap = _snapshot(rates)
    sem_deflacao = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=200000,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim="2025-12",
        valor_cobrado_cents=None,
        aplicar_deflacao=False,
    )
    com_deflacao = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=200000,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim="2025-12",
        valor_cobrado_cents=None,
        aplicar_deflacao=True,
    )
    assert sem_deflacao.novo_aluguel_cents == 200000
    assert com_deflacao.novo_aluguel_cents is not None
    assert com_deflacao.novo_aluguel_cents < 200000


def test_reajuste_competencia_ausente_retorna_dados_insuficientes() -> None:
    rates = {f"2025-{m:02d}": "0.50" for m in range(1, 6)}
    snap = _snapshot(rates)
    res = calcular_reajuste(
        snapshot=snap,
        aluguel_atual_cents=250000,
        indice=IndexName.IPCA,
        competencia_inicio="2025-01",
        competencia_fim="2025-12",
        valor_cobrado_cents=None,
        aplicar_deflacao=True,
    )
    assert res.veredito == Verdict.DADOS_INSUFICIENTES
    assert res.novo_aluguel_cents is None
    assert "2025-06" in res.competencias_ausentes
    assert len(res.competencias_ausentes) == 7
