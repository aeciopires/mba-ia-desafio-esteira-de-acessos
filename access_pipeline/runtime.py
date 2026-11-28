"""Process-wide services shared by the workflow nodes, the plugins and the API.

Workflow nodes are plain functions, so they reach the store, the directory and
the system clients through this registry, which the API initializes on startup.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from access_pipeline.config import Settings
from access_pipeline.directory.mcp_client import DirectoryClient
from access_pipeline.logging_setup import current_request_id
from access_pipeline.policy.engine import load_policy
from access_pipeline.store.db import PipelineStore
from access_pipeline.systems.http import CallRecord, RetryPolicy, SystemsTransport
from access_pipeline.systems.provisioning import SystemClients
from access_pipeline.telemetry import (
    PIPELINE_DIRECTORY_QUERIES,
    PIPELINE_SYSTEM_CALL_LATENCY,
    PIPELINE_SYSTEM_CALLS,
    PIPELINE_SYSTEM_RETRIES,
)


@dataclass
class Runtime:
    settings: Settings
    store: PipelineStore
    directory: DirectoryClient
    clients: SystemClients
    policy: dict[str, Any]

    @property
    def admission_retry(self) -> RetryPolicy:
        s = self.settings
        return RetryPolicy(s.retry_max_attempts, s.retry_base_delay_s, s.retry_max_delay_s)

    @property
    def offboarding_retry(self) -> RetryPolicy:
        s = self.settings
        return RetryPolicy(s.offboarding_retry_max_attempts, s.retry_base_delay_s, s.retry_max_delay_s)

    async def audit(self, etapa: str, detalhe: Any, pedido_id: str | None = None) -> None:
        pid = pedido_id or current_request_id.get()
        if pid:
            await self.store.add_event(pid, etapa, detalhe)


logger = logging.getLogger(__name__)

_runtime: Runtime | None = None


def build_runtime(settings: Settings) -> Runtime:
    store = PipelineStore(settings.pipeline_db_path)
    directory = DirectoryClient(settings.nimbus_directory_url)
    transport = SystemsTransport(settings.nimbus_systems_url, timeout_s=settings.systems_http_timeout_s)
    runtime = Runtime(settings, store, directory, SystemClients.build(transport), load_policy(settings.policy_path))

    async def on_call(record: CallRecord) -> None:
        PIPELINE_SYSTEM_CALLS.labels(record.system, record.operation, record.outcome).inc()
        PIPELINE_SYSTEM_CALL_LATENCY.labels(record.system).observe(record.duration_s)
        if record.outcome == "falha_transitoria":
            PIPELINE_SYSTEM_RETRIES.labels(record.system, str(record.status or "transporte")).inc()
            logger.warning(
                "%s %s %s: falha transitória (HTTP %s%s), tentativa %d; vai tentar de novo sem duplicar",
                record.system,
                record.operation,
                record.target,
                record.status,
                f", {record.error}" if record.error else "",
                record.attempt,
            )
        else:
            logger.info(
                "%s %s %s -> HTTP %s (%s, tentativa %d)",
                record.system,
                record.operation,
                record.target,
                record.status,
                record.outcome,
                record.attempt,
            )
        await runtime.audit("chamada_sistema", record.to_dict())

    async def on_query(tool: str, args: dict, result: dict | None, duration: float, error: str | None) -> None:
        PIPELINE_DIRECTORY_QUERIES.labels(tool, "erro" if error else "ok").inc()
        detail: dict[str, Any] = {"ferramenta": tool, "argumentos": args, "duracao_ms": round(duration * 1000)}
        if error:
            detail["erro"] = error
        else:
            detail["encontrado"] = result.get("encontrado", True) if isinstance(result, dict) else True
        await runtime.audit("consulta_diretorio", detail)

    transport.observers.append(on_call)
    directory.observers.append(on_query)
    return runtime


def set_runtime(runtime: Runtime | None) -> None:
    global _runtime
    _runtime = runtime


def get_runtime() -> Runtime:
    if _runtime is None:
        raise RuntimeError("runtime not initialized: start the API through access_pipeline.api.app")
    return _runtime
