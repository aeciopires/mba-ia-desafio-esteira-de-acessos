"""Prometheus metrics and OpenTelemetry tracing setup."""

from __future__ import annotations

import logging

from prometheus_client import Counter, Gauge, Histogram

from access_pipeline.config import Settings
from access_pipeline.version import __version__

logger = logging.getLogger(__name__)

# --- ADK / LLM metrics -------------------------------------------------------------

ADK_MODEL_CALLS = Counter("adk_model_calls_total", "LLM calls made by ADK agents", ["agent", "model", "status"])
ADK_MODEL_LATENCY = Histogram(
    "adk_model_latency_seconds", "LLM call latency", ["agent", "model"], buckets=(0.25, 0.5, 1, 2, 4, 8, 15, 30, 60, 120)
)
ADK_TOKENS = Counter("adk_tokens_total", "Tokens used by LLM calls", ["agent", "model", "kind"])
ADK_AGENT_RUNS = Counter("adk_agent_runs_total", "Agent executions", ["agent"])
ADK_TOOL_CALLS = Counter("adk_tool_calls_total", "Tool calls made by agents", ["tool", "status"])
ADK_RUN_ERRORS = Counter("adk_run_errors_total", "Errors raised inside an ADK invocation", ["kind"])

# --- business metrics ----------------------------------------------------------------

PIPELINE_REQUESTS = Counter("pipeline_requests_total", "Requests (pedidos) by type and final status", ["type", "status"])
PIPELINE_REQUESTS_OPENED = Counter("pipeline_requests_opened_total", "Requests opened through the API")
PIPELINE_PENDING = Gauge("pipeline_pending", "Requests currently waiting for a human answer", ["type"])
PIPELINE_QUESTIONS = Counter("pipeline_hr_questions_total", "Questions sent to HR", ["reason"])
PIPELINE_APPROVALS = Counter("pipeline_approvals_total", "Manager decisions", ["decision"])
PIPELINE_ACCESS_CHANGES = Counter("pipeline_access_changes_total", "Access changes in the Nimbus systems", ["system", "action", "result"])
PIPELINE_SYSTEM_CALLS = Counter(
    "pipeline_system_calls_total", "HTTP attempts against the Nimbus systems", ["system", "operation", "outcome"]
)
PIPELINE_SYSTEM_RETRIES = Counter("pipeline_system_retries_total", "Transient failures that caused a retry", ["system", "reason"])
PIPELINE_SYSTEM_CALL_LATENCY = Histogram(
    "pipeline_system_call_seconds",
    "Latency of HTTP attempts against the Nimbus systems",
    ["system"],
    buckets=(0.1, 0.25, 0.5, 0.8, 1, 1.5, 2, 4, 8),
)
PIPELINE_BRANCH_DURATION = Histogram(
    "pipeline_branch_duration_seconds",
    "Duration of a provisioning/revocation branch",
    ["system", "action"],
    buckets=(0.5, 1, 2, 4, 8, 16, 32, 64),
)
PIPELINE_DIRECTORY_QUERIES = Counter("pipeline_directory_queries_total", "MCP directory queries", ["tool", "status"])
PIPELINE_INFO = Gauge("pipeline_info", "Build information", ["version"])
PIPELINE_INFO.labels(version=__version__).set(1)


def setup_tracing(settings: Settings) -> None:
    """Export ADK, FastAPI and httpx spans through OTLP (Jaeger) when OTEL_ENABLED=true."""
    if not settings.otel_enabled:
        logger.info("OpenTelemetry desabilitado (OTEL_ENABLED=false)")
        return
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": settings.otel_service_name, "service.version": __version__})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint, insecure=True)))
        trace.set_tracer_provider(provider)
        HTTPXClientInstrumentor().instrument()
        logger.info("OpenTelemetry habilitado, exportando para %s", settings.otel_exporter_otlp_endpoint)
    except Exception as error:  # noqa: BLE001 - tracing is optional; never block the API
        logger.error("[E-OTEL] Falha ao configurar OpenTelemetry (%r). Siga sem traces ou confira OTEL_EXPORTER_OTLP_ENDPOINT.", error)


def instrument_fastapi(app, settings: Settings) -> None:
    if not settings.otel_enabled:
        return
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="metrics,health")
    except Exception as error:  # noqa: BLE001
        logger.error("[E-OTEL] Falha ao instrumentar FastAPI: %r", error)
