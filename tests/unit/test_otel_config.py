"""Testes unitários da configuração OpenTelemetry OTLP opcional."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from inquilino_certo.infrastructure import metrics


def test_build_tracer_provider_offline_has_no_otlp_exporter() -> None:
    provider = metrics.build_tracer_provider(
        service_name="inquilino-certo",
        env="local",
        otlp_endpoint=None,
    )
    try:
        assert isinstance(provider, TracerProvider)
        processors: tuple[object, ...] = tuple(
            getattr(provider._active_span_processor, "_span_processors", ())
        )
        assert len(processors) == 0
    finally:
        provider.shutdown()


def test_build_tracer_provider_with_endpoint_attaches_batch_exporter() -> None:
    fake_exporter = MagicMock()
    fake_exporter.force_flush.return_value = True
    fake_exporter.shutdown.return_value = None
    with patch.object(metrics, "OTLPSpanExporter", return_value=fake_exporter) as mock_cls:
        provider = metrics.build_tracer_provider(
            service_name="inquilino-certo",
            env="production",
            otlp_endpoint="https://tempo.example.com/otlp/v1/traces",
        )
    try:
        mock_cls.assert_called_once_with(endpoint="https://tempo.example.com/otlp/v1/traces")
        processors: tuple[object, ...] = tuple(
            getattr(provider._active_span_processor, "_span_processors", ())
        )
        assert len(processors) == 1
        assert isinstance(processors[0], BatchSpanProcessor)
    finally:
        provider.shutdown()


def test_flush_otel_calls_force_flush_without_raising() -> None:
    fake_provider = MagicMock(spec=TracerProvider)
    fake_provider.force_flush.return_value = True
    with patch.object(trace, "get_tracer_provider", return_value=fake_provider):
        assert metrics.flush_otel(timeout_millis=500) is True
    fake_provider.force_flush.assert_called_once_with(timeout_millis=500)

    with patch.object(trace, "get_tracer_provider", return_value=object()):
        assert metrics.flush_otel() is True
