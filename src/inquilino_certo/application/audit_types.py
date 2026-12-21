"""Tipos e portas do grafo multiagente de auditoria (application layer)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from inquilino_certo.domain.contract_audit import AuditFinding, LegalArticle
from inquilino_certo.domain.models import IndexName, Verdict


class LegalRagPort(Protocol):
    def search(self, query: str, *, top_k: int = 5) -> list[LegalArticle]: ...


class LLMCompletionResult(Protocol):
    @property
    def content(self) -> str: ...

    @property
    def provider(self) -> str: ...

    @property
    def tokens_in(self) -> int: ...

    @property
    def tokens_out(self) -> int: ...


class AIGatewayPort(Protocol):
    async def complete_json(
        self, *, system_prompt: str, prompt_sha: str, user_payload: str
    ) -> LLMCompletionResult: ...


@dataclass(frozen=True, slots=True)
class RiskTriageResult:
    tema: str
    confianca: float
    origem: str


class ClauseRiskClassifierPort(Protocol):
    def classify(self, text: str) -> RiskTriageResult: ...


@dataclass(frozen=True, slots=True)
class AgentStepTrace:
    agente: str
    status: str
    duration_ms: float
    tokens_in: int
    tokens_out: int
    nota: str


@dataclass(frozen=True, slots=True)
class AuditGraphInput:
    aluguel_cents: int | None
    indice: IndexName | None
    multa_base_alugueis: Decimal | None
    prazo_meses: int | None
    clausulas_texto: str


@dataclass(frozen=True, slots=True)
class AuditGraphOutput:
    veredito: Verdict
    achados: tuple[AuditFinding, ...]
    evidencias: list[LegalArticle]
    resumo_ia: str | None
    citacoes_validadas_ids: list[str]
    citacoes_bloqueadas: int
    minuta_notificacao: str | None
    provider_usado: str
    prompt_injection_detectado: bool
    pii_mascarados: int
    observacoes: list[str]
    triagem_risco: RiskTriageResult
    steps: list[AgentStepTrace]
