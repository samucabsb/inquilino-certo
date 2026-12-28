"""Rota de vistoria multimodal (BoundedSemaphore pré-body + EXIF strip em bytes)."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.datastructures import UploadFile

from inquilino_certo.api.auth_routes import get_optional_user
from inquilino_certo.application.audit_use_cases import salvar_resumo_vistoria
from inquilino_certo.application.ports import SimulationRepository
from inquilino_certo.domain.models import Verdict
from inquilino_certo.domain.vistoria import VistoriaItemResult
from inquilino_certo.infrastructure.ai_gateway import AIGateway, AIGatewayError
from inquilino_certo.infrastructure.image_sanitizer import (
    MAX_IMAGE_BYTES,
    InvalidImageError,
    sanitize_image_bytes,
)
from inquilino_certo.infrastructure.metrics import (
    VISTORIA_IMAGES_SANITIZED_TOTAL,
    VISTORIA_SEMAPHORE_REJECTED_TOTAL,
)

router = APIRouter(prefix="/api/v1/vistoria", tags=["vistoria"])

MAX_VISTORIA_PAIRS = 5
_MAX_MULTIPART_BYTES = 25 * 1024 * 1024  # 25 MB (5 pares × 4 MB + overhead multipart)


class _StrictVistoriaModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class VistoriaItemDTO(_StrictVistoriaModel):
    ambiente: str
    veredito: Verdict
    classificacao: str
    descricao: str
    observacao_usuario: str
    entrada_sha256: str
    saida_sha256: str
    metadata_bytes_removed: int
    short_circuit: bool


class VistoriaResponse(_StrictVistoriaModel):
    simulacao_id: str
    veredito: Verdict
    generated_at_utc: str
    provider_usado: str
    referencia_legal: str
    itens: list[VistoriaItemDTO]
    relatorio_markdown: str
    observacoes: list[str]


def _parse_verdict(raw: str) -> Verdict:
    for v in Verdict:
        if v.value.lower() == raw.strip().lower():
            return v
    return Verdict.DADOS_INSUFICIENTES


@router.post(
    "/comparar",
    response_model=VistoriaResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["entrada", "saida"],
                        "properties": {
                            "ambiente": {
                                "type": "array",
                                "items": {"type": "string", "maxLength": 80},
                            },
                            "observacao": {
                                "type": "array",
                                "items": {"type": "string", "maxLength": 500},
                            },
                            "entrada": {
                                "type": "array",
                                "items": {"type": "string", "format": "binary"},
                            },
                            "saida": {
                                "type": "array",
                                "items": {"type": "string", "format": "binary"},
                            },
                        },
                    }
                }
            },
        }
    },
)
async def comparar_vistoria(request: Request) -> Response:
    content_length_raw = request.headers.get("content-length")
    if content_length_raw is not None:
        try:
            content_length = int(content_length_raw)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Content-Length inválido.") from exc
        if content_length > _MAX_MULTIPART_BYTES:
            return JSONResponse(
                status_code=413,
                media_type="application/problem+json",
                content={
                    "type": "urn:inquilino-certo:payload-too-large",
                    "title": "Requisição muito grande",
                    "status": 413,
                    "detail": "Envio excede o limite total de 25 MB para vistoria.",
                    "instance": "/api/v1/vistoria/comparar",
                },
            )

    sem: asyncio.BoundedSemaphore = request.app.state.vistoria_semaphore

    # Anti-OOM pré-body: adquire vaga ANTES de ler bytes do multipart.
    if sem.locked():
        VISTORIA_SEMAPHORE_REJECTED_TOTAL.inc()
        return JSONResponse(
            status_code=503,
            media_type="application/problem+json",
            headers={"Retry-After": "5"},
            content={
                "type": "urn:inquilino-certo:vistoria-busy",
                "title": "Serviço ocupado",
                "status": 503,
                "detail": "Muitas vistorias em processamento. Aguarde alguns segundos.",
                "instance": "/api/v1/vistoria/comparar",
            },
        )

    async with sem:
        form = await request.form()
        ambientes = [str(v).strip()[:80] for v in form.getlist("ambiente")]
        observacoes_usuario = [str(v).strip()[:500] for v in form.getlist("observacao")]
        entradas = [f for f in form.getlist("entrada") if isinstance(f, UploadFile)]
        saidas = [f for f in form.getlist("saida") if isinstance(f, UploadFile)]

        if not entradas or len(entradas) != len(saidas):
            raise HTTPException(
                status_code=422,
                detail="Envie ao menos 1 par completo de fotos (entrada e saída).",
            )
        if len(entradas) > MAX_VISTORIA_PAIRS:
            raise HTTPException(
                status_code=422,
                detail=f"Limite máximo de {MAX_VISTORIA_PAIRS} pares por vistoria.",
            )

        gateway: AIGateway = request.app.state.ai_gateway
        sys_prompt, prompt_sha = request.app.state.prompts["vistoria_comparar"]
        results: list[VistoriaItemResult] = []
        notes: list[str] = [
            "Fotos processadas apenas em memória após remoção de metadados EXIF/GPS/XMP."
        ]
        provider_usado = "deterministic_sha256"

        for idx, (ent_file, sai_file) in enumerate(zip(entradas, saidas, strict=True)):
            ambiente = (
                ambientes[idx] if idx < len(ambientes) and ambientes[idx] else f"Ambiente {idx + 1}"
            )
            obs = observacoes_usuario[idx] if idx < len(observacoes_usuario) else ""
            raw_ent = await ent_file.read(MAX_IMAGE_BYTES + 1)
            raw_sai = await sai_file.read(MAX_IMAGE_BYTES + 1)
            try:
                san_ent = sanitize_image_bytes(raw_ent)
                san_sai = sanitize_image_bytes(raw_sai)
            except InvalidImageError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

            VISTORIA_IMAGES_SANITIZED_TOTAL.labels(mime_type=san_ent.mime_type).inc()
            VISTORIA_IMAGES_SANITIZED_TOTAL.labels(mime_type=san_sai.mime_type).inc()
            removed_total = san_ent.metadata_bytes_removed + san_sai.metadata_bytes_removed

            if san_ent.sha256 == san_sai.sha256:
                results.append(
                    VistoriaItemResult(
                        ambiente=ambiente,
                        veredito=Verdict.CONFERE,
                        classificacao="sem_alteracao",
                        descricao="Imagens byte-a-byte idênticas após sanitização (SHA-256 igual).",
                        observacao_usuario=obs,
                        entrada_sha256=san_ent.sha256,
                        saida_sha256=san_sai.sha256,
                        metadata_bytes_removed=removed_total,
                        short_circuit=True,
                    )
                )
                continue

            try:
                gw_res = await gateway.compare_images_json(
                    system_prompt=sys_prompt,
                    prompt_sha=prompt_sha,
                    ambiente=ambiente,
                    observacao_usuario=obs,
                    entrada_bytes=san_ent.data,
                    saida_bytes=san_sai.data,
                    entrada_sha256=san_ent.sha256,
                    saida_sha256=san_sai.sha256,
                )
                provider_usado = gw_res.provider
                parsed = json.loads(gw_res.content)
                veredito = _parse_verdict(str(parsed.get("veredito", "Dados insuficientes")))
                classificacao = str(parsed.get("classificacao", "inconclusivo"))[:60]
                descricao = str(
                    parsed.get("descricao", "Análise visual concluída sem detalhes adicionais.")
                )[:800]
            except (AIGatewayError, json.JSONDecodeError):
                provider_usado = "manual_fallback"
                veredito = Verdict.DADOS_INSUFICIENTES
                classificacao = "inconclusivo"
                descricao = (
                    "Modelo de visão indisponível ou retornou resposta inválida. "
                    "Mantenha as fotos e revise este ambiente manualmente."
                )
                notes.append(f"Fallback manual ativado em '{ambiente}'.")

            results.append(
                VistoriaItemResult(
                    ambiente=ambiente,
                    veredito=veredito,
                    classificacao=classificacao,
                    descricao=descricao,
                    observacao_usuario=obs,
                    entrada_sha256=san_ent.sha256,
                    saida_sha256=san_sai.sha256,
                    metadata_bytes_removed=removed_total,
                    short_circuit=False,
                )
            )

        user = get_optional_user(request)
        repo: SimulationRepository = request.app.state.simulation_repo
        sim_id, overall, now_utc, relatorio_md = salvar_resumo_vistoria(
            repo=repo,
            results=results,
            provider_usado=provider_usado,
            user_id=user.id if user is not None else None,
        )

        dto = VistoriaResponse(
            simulacao_id=sim_id,
            veredito=overall,
            generated_at_utc=now_utc,
            provider_usado=provider_usado,
            referencia_legal="Lei nº 8.245/1991, art. 23, III",
            itens=[
                VistoriaItemDTO(
                    ambiente=i.ambiente,
                    veredito=i.veredito,
                    classificacao=i.classificacao,
                    descricao=i.descricao,
                    observacao_usuario=i.observacao_usuario,
                    entrada_sha256=i.entrada_sha256,
                    saida_sha256=i.saida_sha256,
                    metadata_bytes_removed=i.metadata_bytes_removed,
                    short_circuit=i.short_circuit,
                )
                for i in results
            ],
            relatorio_markdown=relatorio_md,
            observacoes=notes,
        )
        return JSONResponse(status_code=200, content=dto.model_dump(mode="json"))
