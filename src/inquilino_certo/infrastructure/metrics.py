"""Métricas Prometheus e configuração OpenTelemetry no runtime real (T3)."""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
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


def configure_otel(*, service_name: str = "inquilino-certo", env: str = "local") -> None:
    """Configura TracerProvider local para spans (http.request, rag.search, ai.complete_json).

    Nota (anti-overengineering): sem exporter OTLP embutido ainda — spans operam em
    memória até que haja um collector real (gatilho: adicionar exporter OTLP quando
    ``OTEL_EXPORTER_OTLP_ENDPOINT`` passar a ser provisionado em staging/produção).
    """
    global _OTEL_CONFIGURED
    if _OTEL_CONFIGURED:
        return
    resource = Resource.create({"service.name": service_name, "deployment.environment": env})
    provider = TracerProvider(resource=resource)
    trace.set_tracer_provider(provider)
    _OTEL_CONFIGURED = True
