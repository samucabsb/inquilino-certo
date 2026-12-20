from decimal import Decimal

import pytest

from inquilino_certo.domain.money import (
    cents_to_decimal,
    decimal_to_cents,
    ensure_non_negative_cents,
    ensure_positive_cents,
    round_decimal_4,
    round_money,
)


def test_cents_to_decimal_exact() -> None:
    assert cents_to_decimal(250050) == Decimal("2500.50")
    assert cents_to_decimal(0) == Decimal("0.00")


def test_decimal_to_cents_round_half_up() -> None:
    assert decimal_to_cents(Decimal("10.005")) == 1001
    assert decimal_to_cents(Decimal("10.004")) == 1000
    assert decimal_to_cents(Decimal("2500.00")) == 250000


def test_reject_float_and_nan() -> None:
    with pytest.raises(TypeError):
        decimal_to_cents(10.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        round_money(Decimal("NaN"))
    with pytest.raises(ValueError):
        round_decimal_4(Decimal("Infinity"))


def test_ensure_cents_bounds() -> None:
    assert ensure_positive_cents(1) == 1
    assert ensure_non_negative_cents(0) == 0
    with pytest.raises(ValueError):
        ensure_positive_cents(0)
    with pytest.raises(ValueError):
        ensure_positive_cents(-5)
    with pytest.raises(ValueError):
        ensure_non_negative_cents(-1)
