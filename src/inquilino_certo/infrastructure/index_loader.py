"""Carregador e validador SHA-256 do snapshot versionado de índices."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from inquilino_certo.domain.models import IndexName, IndexSnapshot


class SnapshotIntegrityError(RuntimeError):
    """Lançada quando o snapshot de índices está ausente, inválido ou adulterado."""


def compute_series_sha256(series_raw: dict[str, dict[str, str]]) -> str:
    canonical = json.dumps(
        series_raw,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def load_index_snapshot(path: Path) -> IndexSnapshot:
    if not path.is_file():
        raise SnapshotIntegrityError(f"Snapshot de índices não encontrado: {path}")

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotIntegrityError("Falha ao ler JSON do snapshot de índices.") from exc

    if not isinstance(raw, dict):
        raise SnapshotIntegrityError("Formato inválido do snapshot de índices.")

    series_raw = raw.get("series")
    expected_sha = raw.get("sha256")
    if not isinstance(series_raw, dict) or not isinstance(expected_sha, str):
        raise SnapshotIntegrityError("Snapshot sem campos obrigatórios 'series' ou 'sha256'.")

    actual_sha = compute_series_sha256(series_raw)
    if actual_sha != expected_sha:
        raise SnapshotIntegrityError(
            "Checksum SHA-256 do snapshot de índices inválido (possível adulteração)."
        )

    parsed: dict[IndexName, dict[str, Decimal]] = {}
    for key, values in series_raw.items():
        try:
            index_name = IndexName(key)
        except ValueError as exc:
            raise SnapshotIntegrityError(f"Índice desconhecido no snapshot: {key}") from exc
        if not isinstance(values, dict):
            raise SnapshotIntegrityError(f"Série inválida para {key}.")
        index_rates: dict[str, Decimal] = {}
        for comp, rate_str in values.items():
            try:
                dec = Decimal(str(rate_str))
            except InvalidOperation as exc:
                raise SnapshotIntegrityError(f"Valor inválido em {key}/{comp}.") from exc
            if not dec.is_finite():
                raise SnapshotIntegrityError(f"Valor não finito em {key}/{comp}.")
            index_rates[str(comp)] = dec
        parsed[index_name] = index_rates

    return IndexSnapshot(
        version=str(raw.get("version", "unknown")),
        fonte=str(raw.get("fonte", "desconhecida")),
        coletado_em_utc=str(raw.get("coletado_em_utc", "")),
        sha256=expected_sha,
        series=parsed,
    )


class StaticIndexProvider:
    """Mantém o snapshot validado em memória (carregado 1× no lifespan)."""

    def __init__(self, snapshot: IndexSnapshot) -> None:
        self._snapshot = snapshot

    def get_snapshot(self) -> IndexSnapshot:
        return self._snapshot
