"""Fábrica FastAPI: lifespan, /health/live, /health/ready, /status, RFC 9457 e headers."""

from __future__ import annotations

import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from inquilino_certo.api.logging_config import configure_logging
from inquilino_certo.api.routes import router as api_router
from inquilino_certo.api.schemas import HealthResponse, StatusResponse
from inquilino_certo.infrastructure.index_loader import StaticIndexProvider, load_index_snapshot
from inquilino_certo.infrastructure.sqlite_repo import SqliteSimulationRepository

logger = logging.getLogger("inquilino_certo.api")


def _problem_response(
    *,
    status: int,
    title: str,
    detail: str,
    instance: str,
    problem_type: str = "about:blank",
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        media_type="application/problem+json",
        content={
            "type": problem_type,
            "title": title,
            "status": status,
            "detail": detail,
            "instance": instance,
        },
    )


def _parse_cors_origins(raw: str) -> list[str]:
    return [origin.strip() for origin in raw.split(",") if origin.strip() and origin.strip() != "*"]


def create_app(
    *,
    env: str | None = None,
    db_path: Path | None = None,
    snapshot_path: Path | None = None,
    static_web_dir: Path | None = None,
) -> FastAPI:
    app_env = env or os.getenv("APP_ENV", "local")
    commit_sha = os.getenv("APP_COMMIT_SHA", "dev")
    log_level = os.getenv("LOG_LEVEL", "INFO")
    busy_timeout_ms = int(os.getenv("SQLITE_BUSY_TIMEOUT_MS", "5000"))
    resolved_db = db_path or Path(os.getenv("SQLITE_DB_PATH", "data/inquilino_certo.db"))
    resolved_snapshot = snapshot_path or Path(
        os.getenv("INDICES_SNAPSHOT_PATH", "data/indices_snapshot.json")
    )
    resolved_static = static_web_dir or Path(os.getenv("STATIC_WEB_DIR", "apps/web/dist"))
    cors_origins = _parse_cors_origins(
        os.getenv("CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173")
    )

    configure_logging(log_level)

    @asynccontextmanager
    async def lifespan(instance: FastAPI) -> AsyncIterator[None]:
        snapshot = load_index_snapshot(resolved_snapshot)
        repo = SqliteSimulationRepository(resolved_db, busy_timeout_ms=busy_timeout_ms)
        instance.state.index_provider = StaticIndexProvider(snapshot)
        instance.state.simulation_repo = repo
        instance.state.snapshot_version = snapshot.version
        logger.info(
            "app_started",
            extra={
                "env": app_env,
                "commit_sha": commit_sha,
                "snapshot_version": snapshot.version,
            },
        )
        try:
            yield
        finally:
            repo.close()
            logger.info("app_stopped", extra={"env": app_env, "commit_sha": commit_sha})

    is_local = app_env == "local"
    instance = FastAPI(
        title="Inquilino Certo API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if is_local else None,
        redoc_url="/redoc" if is_local else None,
        openapi_url="/openapi.json" if is_local else None,
    )

    if cors_origins:
        instance.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Content-Type", "Idempotency-Key", "X-Request-ID"],
        )

    @instance.middleware("http")
    async def request_context_and_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        logger.info(
            "http_request",
            extra={
                "request_id": req_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    @instance.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        return _problem_response(
            status=exc.status_code,
            title="Erro na requisição",
            detail=str(exc.detail),
            instance=request.url.path,
        )

    @instance.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        _exc: RequestValidationError,
    ) -> JSONResponse:
        return _problem_response(
            status=422,
            title="Dados de entrada inválidos",
            detail="Verifique os campos obrigatórios, datas e valores informados.",
            instance=request.url.path,
            problem_type="urn:inquilino-certo:validation-error",
        )

    @instance.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        return _problem_response(
            status=422,
            title="Regra de entrada inválida",
            detail=str(exc),
            instance=request.url.path,
            problem_type="urn:inquilino-certo:domain-validation-error",
        )

    @instance.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "unhandled_exception",
            extra={"error_type": type(exc).__name__, "path": request.url.path},
        )
        return _problem_response(
            status=500,
            title="Erro interno do servidor",
            detail="Não foi possível concluir a requisição. Tente novamente.",
            instance=request.url.path,
        )

    @instance.get("/health/live", response_model=HealthResponse, tags=["ops"])
    async def health_live() -> HealthResponse:
        return HealthResponse(status="ok")

    @instance.get("/health/ready", response_model=HealthResponse, tags=["ops"])
    async def health_ready(request: Request) -> Response:
        repo: SqliteSimulationRepository | None = getattr(
            request.app.state, "simulation_repo", None
        )
        if repo is None or not repo.ping():
            return _problem_response(
                status=503,
                title="Serviço indisponível",
                detail="Dependência de persistência ainda não está pronta.",
                instance="/health/ready",
            )
        return JSONResponse(status_code=200, content={"status": "ready"})

    @instance.get("/status", response_model=StatusResponse, tags=["ops"])
    async def status(request: Request) -> StatusResponse:
        snap_version = str(getattr(request.app.state, "snapshot_version", "unknown"))
        return StatusResponse(
            status="ok",
            env=str(app_env),
            commit_sha=commit_sha,
            snapshot_version=snap_version,
        )

    instance.include_router(api_router)

    if resolved_static.is_dir():
        instance.mount("/", StaticFiles(directory=str(resolved_static), html=True), name="web")

    return instance


app = create_app()
