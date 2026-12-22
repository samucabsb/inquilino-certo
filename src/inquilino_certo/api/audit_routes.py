"""Rotas finas da Fase 2: busca legal RAG FTS5, extração HITL e auditoria de contrato."""

from __future__ import annotations

import asyncio
import os
from decimal import Decimal, InvalidOperation
from typing import Literal

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from inquilino_certo.api.auth_routes import get_optional_user
from inquilino_certo.application.audit_use_cases import executar_auditoria_contrato
from inquilino_certo.application.ports import SimulationRepository
from inquilino_certo.domain.contract_audit import extract_fields_deterministic, redact_pii
from inquilino_certo.domain.models import IndexName, Verdict
from inquilino_certo.infrastructure.ai_gateway import AIGateway
from inquilino_certo.infrastructure.legal_rag import LegalRagIndex, SearchMode
from inquilino_certo.infrastructure.metrics import AI_GUARDRAIL_BLOCKS_TOTAL
from inquilino_certo.infrastructure.pdf_extractor import (
    MAX_PDF_BYTES,
    InvalidPdfError,
    extract_text_from_pdf_bytes,
)

router = APIRouter(prefix="/api/v1", tags=["rag-e-contratos"])

_MAX_AUDIT_TEXT_CHARS = 20_000


class _StrictAuditModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class LegalArticleDTO(_StrictAuditModel):
    id: str
    lei: str
    artigo: str
    citacao: str
    url: str
    texto: str


class RagSearchResponse(_StrictAuditModel):
    veredito: Verdict
    corpus_version: str
    corpus_sha256: str
    modo_busca: str = "hybrid"
    embedder_usado: str = "hash-ngram-v1"
    resultados: list[LegalArticleDTO]


class ExtractContractResponse(_StrictAuditModel):
    exige_confirmacao_humana: bool
    aluguel_cents: int | None
    indice: IndexName | None
    multa_base_alugueis: str | None
    prazo_meses: int | None
    data_inicio: str | None
    data_fim: str | None
    clausulas_atencao: list[str]
    pii_mascarados: int
    prompt_injection_detectado: bool
    texto_redigido: str
    texto_truncado: bool
    texto_redigido_preview: str


class AuditContractRequest(_StrictAuditModel):
    confirmado_pelo_usuario: bool = Field(
        description="Obrigatório true: garante etapa HITL antes do veredito."
    )
    aluguel_cents: int | None = Field(default=None, gt=0, le=1_000_000_000)
    indice: IndexName | None = None
    multa_base_alugueis: str | None = Field(default=None, pattern=r"^\d+(\.\d+)?$")
    prazo_meses: int | None = Field(default=None, gt=0, le=600)
    clausulas_texto: str = Field(default="", max_length=20_000)


class AuditFindingDTO(_StrictAuditModel):
    tema: str
    veredito: Verdict
    detalhe: str
    citacao_sugerida: str | None


class AgentStepDTO(_StrictAuditModel):
    agente: str
    status: str
    duration_ms: float
    tokens_in: int
    tokens_out: int
    nota: str


class TriagemRiscoDTO(_StrictAuditModel):
    tema: str
    confianca: float
    origem: str


class AuditContractResponse(_StrictAuditModel):
    simulacao_id: str
    veredito: Verdict
    achados: list[AuditFindingDTO]
    evidencias_legais: list[LegalArticleDTO]
    resumo_ia: str | None
    citacoes_validadas_ids: list[str]
    citacoes_bloqueadas: int = 0
    minuta_notificacao: str | None = None
    triagem_risco: TriagemRiscoDTO | None = None
    steps: list[AgentStepDTO] = Field(default_factory=list)
    provider_usado: str
    prompt_injection_detectado: bool
    pii_mascarados: int
    observacoes: list[str]


def _rag(request: Request) -> LegalRagIndex:
    rag: LegalRagIndex = request.app.state.legal_rag
    return rag


@router.get("/rag/buscar", response_model=RagSearchResponse)
async def buscar_base_legal(
    request: Request,
    q: str = Query(min_length=2, max_length=200),
    top_k: int = Query(default=4, ge=1, le=8),
    mode: Literal["hybrid", "bm25", "dense"] = Query(default="hybrid"),
) -> RagSearchResponse:
    rag = _rag(request)
    search_mode: SearchMode = mode
    hits = await asyncio.to_thread(rag.search, q, top_k=top_k, mode=search_mode)
    veredito = Verdict.CONFERE if hits else Verdict.DADOS_INSUFICIENTES
    return RagSearchResponse(
        veredito=veredito,
        corpus_version=rag.version,
        corpus_sha256=rag.sha256,
        modo_busca=search_mode,
        embedder_usado=rag.embedder_name,
        resultados=[
            LegalArticleDTO(
                id=a.id,
                lei=a.lei,
                artigo=a.artigo,
                citacao=a.citacao,
                url=a.url,
                texto=a.texto,
            )
            for a in hits
        ],
    )


@router.post("/contratos/extrair", response_model=ExtractContractResponse)
async def extrair_contrato(
    texto: str | None = Form(default=None),
    arquivo: UploadFile | None = File(default=None),  # noqa: B008
) -> ExtractContractResponse:
    raw_text = ""
    if arquivo is not None and arquivo.filename:
        file_bytes = await arquivo.read(MAX_PDF_BYTES + 1)
        try:
            raw_text = await asyncio.to_thread(extract_text_from_pdf_bytes, file_bytes)
        except InvalidPdfError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    elif texto and texto.strip():
        raw_text = texto.strip()[:50_000]
    else:
        raise HTTPException(
            status_code=422,
            detail="Envie um arquivo PDF nativo ou cole o texto do contrato.",
        )

    redacted_text, pii_count = redact_pii(raw_text)
    extracted = extract_fields_deterministic(raw_text)
    if extracted.prompt_injection_detected:
        AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="prompt_injection").inc()

    texto_truncado = len(redacted_text) > _MAX_AUDIT_TEXT_CHARS
    texto_redigido = redacted_text[:_MAX_AUDIT_TEXT_CHARS]

    return ExtractContractResponse(
        exige_confirmacao_humana=True,
        aluguel_cents=extracted.aluguel_cents,
        indice=extracted.indice,
        multa_base_alugueis=extracted.multa_base_alugueis,
        prazo_meses=extracted.prazo_meses,
        data_inicio=extracted.data_inicio.isoformat() if extracted.data_inicio else None,
        data_fim=extracted.data_fim.isoformat() if extracted.data_fim else None,
        clausulas_atencao=list(extracted.clausulas_atencao),
        pii_mascarados=pii_count,
        prompt_injection_detectado=extracted.prompt_injection_detected,
        texto_redigido=texto_redigido,
        texto_truncado=texto_truncado,
        texto_redigido_preview=texto_redigido[:1500],
    )


@router.post("/contratos/auditar", response_model=AuditContractResponse)
async def auditar_contrato(
    payload: AuditContractRequest,
    request: Request,
) -> AuditContractResponse:
    if not payload.confirmado_pelo_usuario:
        raise HTTPException(
            status_code=422,
            detail="Confirme os campos lidos antes de gerar a auditoria (etapa HITL obrigatória).",
        )

    multa_dec: Decimal | None = None
    if payload.multa_base_alugueis is not None:
        try:
            multa_dec = Decimal(payload.multa_base_alugueis)
        except InvalidOperation as exc:
            raise HTTPException(status_code=422, detail="Multa base inválida.") from exc

    gateway: AIGateway = request.app.state.ai_gateway
    repo: SimulationRepository = request.app.state.simulation_repo
    classifier = getattr(request.app.state, "clause_classifier", None)
    sys_prompt, prompt_sha = request.app.state.prompts["auditar_contrato"]
    draft_prompt, draft_prompt_sha = request.app.state.prompts["redator_minuta"]
    global_timeout_s = float(os.getenv("AUDIT_GRAPH_TIMEOUT_SECONDS", "50.0"))
    user = get_optional_user(request)

    sim_id, out = await executar_auditoria_contrato(
        rag=_rag(request),
        gateway=gateway,
        repo=repo,
        sys_prompt=sys_prompt,
        prompt_sha=prompt_sha,
        draft_prompt=draft_prompt,
        draft_prompt_sha=draft_prompt_sha,
        aluguel_cents=payload.aluguel_cents,
        indice=payload.indice,
        multa_base_alugueis=multa_dec,
        prazo_meses=payload.prazo_meses,
        clausulas_texto=payload.clausulas_texto,
        user_id=user.id if user is not None else None,
        classifier=classifier,
        global_timeout_s=global_timeout_s,
    )
    if out.prompt_injection_detectado:
        AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="prompt_injection").inc()

    return AuditContractResponse(
        simulacao_id=sim_id,
        veredito=out.veredito,
        achados=[
            AuditFindingDTO(
                tema=a.tema,
                veredito=a.veredito,
                detalhe=a.detalhe,
                citacao_sugerida=a.citacao_sugerida,
            )
            for a in out.achados
        ],
        evidencias_legais=[
            LegalArticleDTO(
                id=a.id,
                lei=a.lei,
                artigo=a.artigo,
                citacao=a.citacao,
                url=a.url,
                texto=a.texto,
            )
            for a in out.evidencias
        ],
        resumo_ia=out.resumo_ia,
        citacoes_validadas_ids=out.citacoes_validadas_ids,
        citacoes_bloqueadas=out.citacoes_bloqueadas,
        minuta_notificacao=out.minuta_notificacao,
        triagem_risco=TriagemRiscoDTO(
            tema=out.triagem_risco.tema,
            confianca=out.triagem_risco.confianca,
            origem=out.triagem_risco.origem,
        ),
        steps=[
            AgentStepDTO(
                agente=s.agente,
                status=s.status,
                duration_ms=s.duration_ms,
                tokens_in=s.tokens_in,
                tokens_out=s.tokens_out,
                nota=s.nota,
            )
            for s in out.steps
        ],
        provider_usado=out.provider_usado,
        prompt_injection_detectado=out.prompt_injection_detectado,
        pii_mascarados=out.pii_mascarados,
        observacoes=out.observacoes,
    )
