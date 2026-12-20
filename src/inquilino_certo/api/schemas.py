"""DTOs Pydantic v2 imutáveis (extra='forbid') para contratos HTTP."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from inquilino_certo.domain.models import IndexName, SimulationKind, Verdict

_DecimalStr = Annotated[str, Field(pattern=r"^-?\d+(\.\d+)?$")]


class _StrictModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ReajusteRequest(_StrictModel):
    aluguel_atual_cents: int = Field(gt=0, le=1_000_000_000)
    indice: IndexName
    competencia_inicio: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    competencia_fim: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    valor_cobrado_cents: int | None = Field(default=None, ge=0, le=1_000_000_000)
    aplicar_deflacao: bool = False


class ReajusteLinhaDTO(_StrictModel):
    competencia: str
    variacao_percentual: str
    fator_acumulado: str


class ReajusteResponse(_StrictModel):
    simulacao_id: str
    veredito: Verdict
    indice: IndexName
    snapshot_version: str
    snapshot_sha256: str
    aluguel_atual_cents: int
    novo_aluguel_cents: int | None
    valor_cobrado_cents: int | None
    diferenca_cents: int | None
    fator_acumulado: str | None
    variacao_acumulada_percentual: str | None
    aplicou_deflacao: bool
    memoria_mensal: list[ReajusteLinhaDTO]
    competencias_ausentes: list[str]
    observacoes: list[str]


class MultaRescisaoRequest(_StrictModel):
    aluguel_cents: int = Field(gt=0, le=1_000_000_000)
    multa_base_alugueis: _DecimalStr = "3"
    data_inicio_contrato: date
    data_fim_contrato: date
    data_saida: date
    valor_cobrado_cents: int | None = Field(default=None, ge=0, le=1_000_000_000)
    isencao_transferencia_emprego: bool = False


class MultaRescisaoResponse(_StrictModel):
    simulacao_id: str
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
    observacoes: list[str]


class AtrasoRequest(_StrictModel):
    valor_original_cents: int = Field(gt=0, le=1_000_000_000)
    data_vencimento: date
    data_pagamento: date
    multa_moratoria_percentual: _DecimalStr = "10"
    juros_mensal_percentual: _DecimalStr = "1"
    valor_cobrado_cents: int | None = Field(default=None, ge=0, le=1_000_000_000)
    indice_correcao: IndexName | None = None


class AtrasoResponse(_StrictModel):
    simulacao_id: str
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
    competencias_ausentes: list[str]
    observacoes: list[str]


class IndexInfoResponse(_StrictModel):
    version: str
    fonte: str
    coletado_em_utc: str
    sha256: str
    series_disponiveis: dict[str, list[str]]


class SimulationSummaryDTO(_StrictModel):
    id: str
    kind: SimulationKind
    veredito: Verdict
    summary: str
    created_at_utc: str


class SimulationListResponse(_StrictModel):
    items: list[SimulationSummaryDTO]
    next_cursor: str | None = None


class HealthResponse(_StrictModel):
    status: str


class StatusResponse(_StrictModel):
    status: str
    env: str
    commit_sha: str
    snapshot_version: str


def parse_decimal_param(raw: str) -> Decimal:
    return Decimal(raw)
