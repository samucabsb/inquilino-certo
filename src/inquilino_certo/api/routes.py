"""Rotas HTTP da API v1."""

from __future__ import annotations

from fastapi import APIRouter, Header, Query, Request

from inquilino_certo.api.auth_routes import get_optional_user
from inquilino_certo.api.schemas import (
    AtrasoRequest,
    AtrasoResponse,
    IndexInfoResponse,
    MultaRescisaoRequest,
    MultaRescisaoResponse,
    ReajusteLinhaDTO,
    ReajusteRequest,
    ReajusteResponse,
    SimulationListResponse,
    SimulationSummaryDTO,
    parse_decimal_param,
)
from inquilino_certo.application.ports import IndexProvider, SimulationRepository
from inquilino_certo.application.use_cases import (
    executar_atraso,
    executar_multa_rescisao,
    executar_reajuste,
)

router = APIRouter(prefix="/api/v1", tags=["calculos"])


def _deps(request: Request) -> tuple[IndexProvider, SimulationRepository]:
    index_provider: IndexProvider = request.app.state.index_provider
    repo: SimulationRepository = request.app.state.simulation_repo
    return index_provider, repo


@router.get("/indices", response_model=IndexInfoResponse)
async def obter_indices(request: Request) -> IndexInfoResponse:
    index_provider, _ = _deps(request)
    snap = index_provider.get_snapshot()
    return IndexInfoResponse(
        version=snap.version,
        fonte=snap.fonte,
        coletado_em_utc=snap.coletado_em_utc,
        sha256=snap.sha256,
        series_disponiveis={k.value: sorted(v.keys()) for k, v in snap.series.items()},
    )


@router.post("/calculos/reajuste", response_model=ReajusteResponse)
async def post_reajuste(
    payload: ReajusteRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> ReajusteResponse:
    index_provider, repo = _deps(request)
    user = get_optional_user(request)
    result, sim_id = executar_reajuste(
        index_provider=index_provider,
        repo=repo,
        aluguel_atual_cents=payload.aluguel_atual_cents,
        indice=payload.indice,
        competencia_inicio=payload.competencia_inicio,
        competencia_fim=payload.competencia_fim,
        valor_cobrado_cents=payload.valor_cobrado_cents,
        aplicar_deflacao=payload.aplicar_deflacao,
        idempotency_key=idempotency_key,
        user_id=user.id if user is not None else None,
    )
    return ReajusteResponse(
        simulacao_id=sim_id,
        veredito=result.veredito,
        indice=result.indice,
        snapshot_version=result.snapshot_version,
        snapshot_sha256=result.snapshot_sha256,
        aluguel_atual_cents=result.aluguel_atual_cents,
        novo_aluguel_cents=result.novo_aluguel_cents,
        valor_cobrado_cents=result.valor_cobrado_cents,
        diferenca_cents=result.diferenca_cents,
        fator_acumulado=(
            str(result.fator_acumulado) if result.fator_acumulado is not None else None
        ),
        variacao_acumulada_percentual=(
            str(result.variacao_acumulada_percentual)
            if result.variacao_acumulada_percentual is not None
            else None
        ),
        aplicou_deflacao=result.aplicou_deflacao,
        memoria_mensal=[
            ReajusteLinhaDTO(
                competencia=linha.competencia,
                variacao_percentual=str(linha.variacao_percentual),
                fator_acumulado=str(linha.fator_acumulado),
            )
            for linha in result.memoria_mensal
        ],
        competencias_ausentes=list(result.competencias_ausentes),
        observacoes=list(result.observacoes),
    )


@router.post("/calculos/multa-rescisao", response_model=MultaRescisaoResponse)
async def post_multa_rescisao(
    payload: MultaRescisaoRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> MultaRescisaoResponse:
    _, repo = _deps(request)
    user = get_optional_user(request)
    result, sim_id = executar_multa_rescisao(
        repo=repo,
        aluguel_cents=payload.aluguel_cents,
        multa_base_alugueis=parse_decimal_param(payload.multa_base_alugueis),
        data_inicio_contrato=payload.data_inicio_contrato,
        data_fim_contrato=payload.data_fim_contrato,
        data_saida=payload.data_saida,
        valor_cobrado_cents=payload.valor_cobrado_cents,
        isencao_transferencia_emprego=payload.isencao_transferencia_emprego,
        idempotency_key=idempotency_key,
        user_id=user.id if user is not None else None,
    )
    return MultaRescisaoResponse(
        simulacao_id=sim_id,
        veredito=result.veredito,
        aluguel_cents=result.aluguel_cents,
        multa_base_cents=result.multa_base_cents,
        multa_devida_cents=result.multa_devida_cents,
        valor_cobrado_cents=result.valor_cobrado_cents,
        diferenca_cents=result.diferenca_cents,
        dias_totais=result.dias_totais,
        dias_cumpridos=result.dias_cumpridos,
        dias_restantes=result.dias_restantes,
        data_inicio_contrato=result.data_inicio_contrato,
        data_fim_contrato=result.data_fim_contrato,
        data_saida=result.data_saida,
        isencao_transferencia_emprego=result.isencao_transferencia_emprego,
        observacoes=list(result.observacoes),
    )


@router.post("/calculos/atraso", response_model=AtrasoResponse)
async def post_atraso(
    payload: AtrasoRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
) -> AtrasoResponse:
    index_provider, repo = _deps(request)
    user = get_optional_user(request)
    result, sim_id = executar_atraso(
        index_provider=index_provider,
        repo=repo,
        valor_original_cents=payload.valor_original_cents,
        data_vencimento=payload.data_vencimento,
        data_pagamento=payload.data_pagamento,
        multa_moratoria_percentual=parse_decimal_param(payload.multa_moratoria_percentual),
        juros_mensal_percentual=parse_decimal_param(payload.juros_mensal_percentual),
        valor_cobrado_cents=payload.valor_cobrado_cents,
        indice_correcao=payload.indice_correcao,
        idempotency_key=idempotency_key,
        user_id=user.id if user is not None else None,
    )
    return AtrasoResponse(
        simulacao_id=sim_id,
        veredito=result.veredito,
        valor_original_cents=result.valor_original_cents,
        dias_atraso=result.dias_atraso,
        multa_moratoria_cents=result.multa_moratoria_cents,
        juros_cents=result.juros_cents,
        correcao_cents=result.correcao_cents,
        total_devido_cents=result.total_devido_cents,
        valor_cobrado_cents=result.valor_cobrado_cents,
        diferenca_cents=result.diferenca_cents,
        indice_correcao=result.indice_correcao,
        competencias_ausentes=list(result.competencias_ausentes),
        observacoes=list(result.observacoes),
    )


@router.get("/simulacoes", response_model=SimulationListResponse)
async def listar_simulacoes(
    request: Request,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: str | None = Query(default=None, max_length=128),
) -> SimulationListResponse:
    _, repo = _deps(request)
    user = get_optional_user(request)
    records, next_cursor = repo.list_page(
        limit=limit,
        user_id=user.id if user is not None else None,
        cursor=cursor,
    )
    return SimulationListResponse(
        items=[
            SimulationSummaryDTO(
                id=rec.id,
                kind=rec.kind,
                veredito=rec.veredito,
                summary=rec.summary,
                created_at_utc=rec.created_at_utc,
            )
            for rec in records
        ],
        next_cursor=next_cursor,
    )
