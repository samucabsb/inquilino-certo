"""Rotas da Fase 2: busca legal RAG FTS5, extração HITL e auditoria de contrato."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from inquilino_certo.api.auth_routes import get_optional_user
from inquilino_certo.application.ports import SimulationRepository
from inquilino_certo.domain.contract_audit import (
    audit_contract_deterministic,
    detect_prompt_injection,
    extract_fields_deterministic,
    redact_pii,
)
from inquilino_certo.domain.models import IndexName, SimulationKind, SimulationRecord, Verdict
from inquilino_certo.infrastructure.ai_gateway import AIGateway, AIGatewayError, load_prompt
from inquilino_certo.infrastructure.legal_rag import LegalRagIndex
from inquilino_certo.infrastructure.metrics import AI_GUARDRAIL_BLOCKS_TOTAL
from inquilino_certo.infrastructure.pdf_extractor import (
    MAX_PDF_BYTES,
    InvalidPdfError,
    extract_text_from_pdf_bytes,
)

router = APIRouter(prefix="/api/v1", tags=["rag-e-contratos"])

_PROMPT_AUDITAR_PATH = Path("prompts/auditar_contrato.md")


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


class AuditContractResponse(_StrictAuditModel):
    simulacao_id: str
    veredito: Verdict
    achados: list[AuditFindingDTO]
    evidencias_legais: list[LegalArticleDTO]
    resumo_ia: str | None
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
) -> RagSearchResponse:
    rag = _rag(request)
    hits = rag.search(q, top_k=top_k)
    veredito = Verdict.CONFERE if hits else Verdict.DADOS_INSUFICIENTES
    return RagSearchResponse(
        veredito=veredito,
        corpus_version=rag.version,
        corpus_sha256=rag.sha256,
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
            raw_text = extract_text_from_pdf_bytes(file_bytes)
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
        texto_redigido_preview=redacted_text[:1500],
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

    redacted_text, pii_count = redact_pii(payload.clausulas_texto)
    injection = detect_prompt_injection(redacted_text)
    if injection:
        AI_GUARDRAIL_BLOCKS_TOTAL.labels(reason="prompt_injection").inc()

    multa_dec: Decimal | None = None
    if payload.multa_base_alugueis is not None:
        try:
            multa_dec = Decimal(payload.multa_base_alugueis)
        except InvalidOperation as exc:
            raise HTTPException(status_code=422, detail="Multa base inválida.") from exc

    overall, achados, queries = audit_contract_deterministic(
        aluguel_cents=payload.aluguel_cents,
        indice=payload.indice,
        multa_base_alugueis=multa_dec,
        prazo_meses=payload.prazo_meses,
        clausulas_texto=redacted_text,
    )

    rag = _rag(request)
    evidencias_map = {}
    for q in queries or ("locacao aluguel multa",):
        for art in rag.search(q, top_k=2):
            evidencias_map[art.id] = art
    evidencias = list(evidencias_map.values())[:6]

    gateway: AIGateway = request.app.state.ai_gateway
    observacoes: list[str] = [
        "Auditoria informativa baseada em campos confirmados pelo usuário; não substitui advogado."
    ]
    if injection:
        observacoes.append(
            "Trecho com tentativa de instrução injetada foi isolado como dado não confiável."
        )

    resumo_ia: str | None = None
    provider_usado = "deterministic_fallback"
    try:
        sys_prompt, prompt_sha = load_prompt(_PROMPT_AUDITAR_PATH)
        ev_block = "\n".join(f"- [{a.id}] {a.citacao}: {a.texto[:350]}" for a in evidencias)
        user_payload = (
            f"<evidencias_legais>\n{ev_block}\n</evidencias_legais>\n"
            f"<documento>\n{redacted_text[:3000]}\n</documento>\n"
            f"<veredito_deterministico>{overall.value}</veredito_deterministico>"
        )
        gw_res = await gateway.complete_json(
            system_prompt=sys_prompt,
            prompt_sha=prompt_sha,
            user_payload=user_payload,
        )
        provider_usado = gw_res.provider
        parsed = json.loads(gw_res.content)
        if isinstance(parsed, dict) and isinstance(parsed.get("resumo"), str):
            resumo_ia = parsed["resumo"][:1000]
    except (AIGatewayError, OSError, json.JSONDecodeError):
        observacoes.append(
            "Provedor de IA indisponível; auditoria entregue apenas com motor determinístico e RAG."
        )

    user = get_optional_user(request)
    repo: SimulationRepository = request.app.state.simulation_repo
    sim_id = str(uuid.uuid4())
    summary = f"Auditoria de contrato: {len(achados)} verificação(ões), {len(evidencias)} artigo(s)"
    # Texto integral do contrato NÃO é persistido (minimização LGPD).
    repo.save(
        SimulationRecord(
            id=sim_id,
            kind=SimulationKind.AUDITORIA_CONTRATO,
            veredito=overall,
            summary=summary,
            payload_json=json.dumps(
                {
                    "aluguel_cents": payload.aluguel_cents,
                    "indice": payload.indice.value if payload.indice else None,
                    "prazo_meses": payload.prazo_meses,
                },
                ensure_ascii=False,
            ),
            result_json=json.dumps({"veredito": overall.value}, ensure_ascii=False),
            created_at_utc=datetime.now(UTC).isoformat(),
            idempotency_key=None,
            user_id=user.id if user is not None else None,
        )
    )

    return AuditContractResponse(
        simulacao_id=sim_id,
        veredito=overall,
        achados=[
            AuditFindingDTO(
                tema=a.tema,
                veredito=a.veredito,
                detalhe=a.detalhe,
                citacao_sugerida=a.citacao_sugerida,
            )
            for a in achados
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
            for a in evidencias
        ],
        resumo_ia=resumo_ia,
        provider_usado=provider_usado,
        prompt_injection_detectado=injection,
        pii_mascarados=pii_count,
        observacoes=observacoes,
    )
