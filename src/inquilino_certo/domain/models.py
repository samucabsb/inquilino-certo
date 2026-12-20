"""Modelos imutáveis de domínio (zero framework)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum


class Verdict(StrEnum):
    CONFERE = "Confere"
    DIVERGE = "Diverge"
    DADOS_INSUFICIENTES = "Dados insuficientes"


class IndexName(StrEnum):
    IPCA = "IPCA"
    IGPM = "IGP-M"


class SimulationKind(StrEnum):
    REAJUSTE = "reajuste"
    MULTA_RESCISAO = "multa_rescisao"
    ATRASO = "atraso"
    AUDITORIA_CONTRATO = "auditoria_contrato"
    VISTORIA = "vistoria"


@dataclass(frozen=True, slots=True)
class IndexSnapshot:
    version: str
    fonte: str
    coletado_em_utc: str
    sha256: str
    series: dict[IndexName, dict[str, Decimal]]


@dataclass(frozen=True, slots=True)
class ReajusteLinhaMensal:
    competencia: str
    variacao_percentual: Decimal
    fator_acumulado: Decimal


@dataclass(frozen=True, slots=True)
class ReajusteResult:
    veredito: Verdict
    indice: IndexName
    snapshot_version: str
    snapshot_sha256: str
    aluguel_atual_cents: int
    novo_aluguel_cents: int | None
    valor_cobrado_cents: int | None
    diferenca_cents: int | None
    fator_acumulado: Decimal | None
    variacao_acumulada_percentual: Decimal | None
    aplicou_deflacao: bool
    memoria_mensal: tuple[ReajusteLinhaMensal, ...]
    competencias_ausentes: tuple[str, ...]
    observacoes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MultaRescisaoResult:
    veredito: Verdict
    aluguel_cents: int
    multa_base_cents: int
    multa_devida_cents: int
    valor_cobrado_cents: int | None
    diferenca_cents: int | None
    dias_totais: int
    dias_cumpridos: int
    dias_restantes: int
    data_inicio_contrato: date
    data_fim_contrato: date
    data_saida: date
    isencao_transferencia_emprego: bool
    observacoes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AtrasoResult:
    veredito: Verdict
    valor_original_cents: int
    dias_atraso: int
    multa_moratoria_cents: int
    juros_cents: int
    correcao_cents: int | None
    total_devido_cents: int | None
    valor_cobrado_cents: int | None
    diferenca_cents: int | None
    indice_correcao: IndexName | None
    competencias_ausentes: tuple[str, ...]
    observacoes: tuple[str, ...]


class IdempotencyConflictError(ValueError):
    """Mesma Idempotency-Key reutilizada com payload diferente (HTTP 409)."""


@dataclass(frozen=True, slots=True)
class SimulationRecord:
    id: str
    kind: SimulationKind
    veredito: Verdict
    summary: str
    payload_json: str
    result_json: str
    created_at_utc: str
    idempotency_key: str | None
    user_id: str | None = None
    payload_sha256: str = ""
