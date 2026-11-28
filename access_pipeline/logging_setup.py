"""Logging setup: text or JSON, always carrying request and trace identifiers."""

from __future__ import annotations

import contextvars
import logging
import sys

from pythonjsonlogger.json import JsonFormatter

# Request id of the pedido being processed, propagated through asyncio tasks.
current_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("current_request_id", default=None)


class ContextFilter(logging.Filter):
    """Adds pedido_id, trace_id and span_id to every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.pedido_id = current_request_id.get() or "-"
        trace_id, span_id = "-", "-"
        try:
            from opentelemetry import trace

            span_context = trace.get_current_span().get_span_context()
            if span_context and span_context.is_valid:
                trace_id = format(span_context.trace_id, "032x")
                span_id = format(span_context.span_id, "016x")
        except Exception:  # noqa: S110  # pragma: no cover - telemetry must never break logging
            pass
        record.trace_id = trace_id
        record.span_id = span_id
        return True


def setup_logging(level: str = "INFO", fmt: str = "text") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(ContextFilter())
    if fmt.lower() == "json":
        handler.setFormatter(
            JsonFormatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s %(pedido_id)s %(trace_id)s %(span_id)s",
                rename_fields={"asctime": "timestamp", "levelname": "level", "name": "logger"},
            )
        )
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s [pedido=%(pedido_id)s trace=%(trace_id)s] %(message)s")
        )
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    # Keep third-party noise down while preserving warnings and errors.
    for noisy in ("httpx", "httpcore", "mcp", "google_genai", "google_adk", "opentelemetry"):
        logging.getLogger(noisy).setLevel(max(logging.WARNING, root.level))
