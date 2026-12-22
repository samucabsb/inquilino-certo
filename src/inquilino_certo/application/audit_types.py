"""Tipos e portas do grafo multiagente de auditoria (application layer)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol, get_args

from inquilino_certo.domain.contract_audit import (
    AuditFinding,
    LegalArticle,
    detect_caucao_excessiva,
    detect_prompt_injection,
)
from inquilino_certo.domain.models import IndexName, Verdict

ClauseRiskTopic = Literal[
    "normal",
    "multa_abusiva",
    "dupla_garantia",
    "indexacao_proibida",
    "condominio_extra",
    "prompt_injection",
]
VALID_CLAUSE_TOPICS: frozenset[str] = frozenset(get_args(ClauseRiskTopic))
TOPIC_QUERIES: dict[ClauseRiskTopic, str] = {
    "dupla_garantia": "garantia locaticia caucao tres meses fiador",
    "condominio_extra": "condomino inadimplente despesas extraordinarias condominio",
    "indexacao_proibida": "moeda estrangeira salario minimo aluguel",
    "multa_abusiva": "multa proporcional rescisao transferencia",
}


class HeuristicRiskClassifier:
    """Fast-path heurístico (< 0,1 ms) alinhado aos rótulos canônicos do classificador ML."""

    def classify(self, text: str) -> RiskTriageResult:
        low = text.lower()
        if detect_prompt_injection(text):
            return RiskTriageResult(tema="prompt_injection", confianca=0.95, origem="heuristic_v2")
        if detect_caucao_excessiva(text) is not None or (
            "fiador" in low and ("caução" in low or "caucao" in low)
        ):
            return RiskTriageResult(tema="dupla_garantia", confianca=0.82, origem="heuristic_v2")
        if "salário mínimo" in low or "salario minimo" in low or "dólar" in low or "dolar" in low:
            return RiskTriageResult(
                tema="indexacao_proibida", confianca=0.78, origem="heuristic_v2"
            )
        if "multa" in low:
            return RiskTriageResult(tema="multa_abusiva", confianca=0.72, origem="heuristic_v2")
        if "condom" in low:
            return RiskTriageResult(tema="condominio_extra", confianca=0.72, origem="heuristic_v2")
        return RiskTriageResult(tema="normal", confianca=0.55, origem="heuristic_v2")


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
    tema: ClauseRiskTopic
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
