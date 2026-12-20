"""Utilitários monetários determinísticos (zero float, ROUND_HALF_UP)."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_CENT = Decimal("0.01")
_FOUR_DECIMALS = Decimal("0.0001")
_HUNDRED = Decimal("100")


def _ensure_decimal(value: Decimal) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError("Valores monetários e taxas exigem Decimal (float é proibido).")
    if not value.is_finite():
        raise ValueError("Valor Decimal não finito (NaN ou Infinity).")
    return value


def ensure_positive_cents(cents: int) -> int:
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise TypeError("Centavos devem ser inteiro.")
    if cents <= 0:
        raise ValueError("Valor em centavos deve ser maior que zero.")
    return cents


def ensure_non_negative_cents(cents: int) -> int:
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise TypeError("Centavos devem ser inteiro.")
    if cents < 0:
        raise ValueError("Valor em centavos não pode ser negativo.")
    return cents


def cents_to_decimal(cents: int) -> Decimal:
    ensure_non_negative_cents(cents)
    return (Decimal(cents) / _HUNDRED).quantize(_CENT, rounding=ROUND_HALF_UP)


def round_money(value: Decimal) -> Decimal:
    dec = _ensure_decimal(value)
    return dec.quantize(_CENT, rounding=ROUND_HALF_UP)


def round_decimal_4(value: Decimal) -> Decimal:
    dec = _ensure_decimal(value)
    return dec.quantize(_FOUR_DECIMALS, rounding=ROUND_HALF_UP)


def decimal_to_cents(value: Decimal) -> int:
    rounded = round_money(value)
    try:
        return int((rounded * _HUNDRED).to_integral_exact(rounding=ROUND_HALF_UP))
    except InvalidOperation as exc:
        raise ValueError("Não foi possível converter Decimal para centavos.") from exc


def format_brl(cents: int) -> str:
    """Formata centavos inteiros em padrão monetário PT-BR (ex.: R$ 1.234,56)."""
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise TypeError("Centavos devem ser inteiro.")
    sign = "-" if cents < 0 else ""
    abs_dec = cents_to_decimal(abs(cents))
    raw = f"{abs_dec:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{sign}R$ {raw}"
