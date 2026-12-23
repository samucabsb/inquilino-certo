"""Métricas Prometheus e configuração OpenTelemetry no runtime real (T3)."""

from __future__ import annotations

import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "inquilino_http_requests_total",
    "Total de requisições HTTP",
    ["method", "path", "status"],
)
HTTP_REQUEST_DURATION = Histogram(
    "inquilino_http_request_duration_seconds",
    "Duração das requisições HTTP em segundos",
    ["method", "path"],
)
AI_TOKENS_TOTAL = Counter(
    "inquilino_ai_tokens_total",
    "Tokens consumidos pelo AI Gateway",
    ["provider", "direction"],
)
AI_CACHE_HITS_TOTAL = Counter(
    "inquilino_ai_cache_hits_total",
    "Acertos no cache exato do AI Gateway",
)
AI_GUARDRAIL_BLOCKS_TOTAL = Counter(
    "inquilino_ai_guardrail_blocks_total",
    "Bloqueios de guardrails (prompt injection / fail-closed / cota)",
    ["reason"],
)
VISTORIA_IMAGES_SANITIZED_TOTAL = Counter(
    "inquilino_vistoria_images_sanitized_total",
    "Total de imagens sanitizadas (EXIF/GPS removidos em bytes)",
    ["mime_type"],
)
VISTORIA_SEMAPHORE_REJECTED_TOTAL = Counter(
    "inquilino_vistoria_semaphore_rejected_total",
    "Requisições de vistoria rejeitadas por saturação (503 pré-body)",
)

_OTEL_CONFIGURED = False


def build_tracer_provider(
    *,
    service_name: str = "inquilino-certo",
    env: str = "local",
    otlp_endpoint: str | None = None,
) -> TracerProvider:
    """Cria TracerProvider; ativa OTLP HTTP somente quando ``otlp_endpoint`` é informado."""
    resource = Resource.create({"service.name": service_name, "deployment.environment": env})
    provider = TracerProvider(resource=resource)
    cleaned_endpoint = (otlp_endpoint or "").strip()
    if cleaned_endpoint:
        # OTLPSpanExporter lê OTEL_EXPORTER_OTLP_HEADERS automaticamente do ambiente.
        exporter = OTLPSpanExporter(endpoint=cleaned_endpoint)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    return provider


def configure_otel(*, service_name: str = "inquilino-certo", env: str = "local") -> None:
    """Configura TracerProvider global; sem env OTLP, opera em memória (zero rede offline)."""
    global _OTEL_CONFIGURED
    if _OTEL_CONFIGURED:
        return
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip() or None
    provider = build_tracer_provider(
        service_name=service_name,
        env=env,
        otlp_endpoint=endpoint,
    )
    trace.set_tracer_provider(provider)
    _OTEL_CONFIGURED = True


def flush_otel(*, timeout_millis: int = 3000) -> bool:
    """Descarrega spans pendentes no shutdown/SIGTERM sem matar o provider global de testes."""
    provider = trace.get_tracer_provider()
    if isinstance(provider, TracerProvider):
        return bool(provider.force_flush(timeout_millis=timeout_millis))
    return True
