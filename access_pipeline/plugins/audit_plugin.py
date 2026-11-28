"""ADK plugin that writes model calls and runtime errors to the request's audit trail.

Business steps (structured request, HR questions, manager decision, system
calls) are written by the code nodes themselves, because an agent's output does
not reach plugins as a node output. This plugin covers what only the framework
sees: each LLM call (model, latency, tokens) and errors raised during a run.
"""

from __future__ import annotations

import time
from typing import Any

from google.adk.plugins.base_plugin import BasePlugin

from access_pipeline.runtime import get_runtime


def _pedido_id(context: Any) -> str | None:
    try:
        return context.state.get("pedido_id")
    except Exception:  # noqa: BLE001
        return None


class AuditPlugin(BasePlugin):
    def __init__(self) -> None:
        super().__init__(name="audit_plugin")
        self._started: dict[str, float] = {}

    async def before_model_callback(self, *, callback_context, llm_request):
        self._started[callback_context.invocation_id + getattr(callback_context, "agent_name", "")] = time.perf_counter()
        return None

    async def after_model_callback(self, *, callback_context, llm_response):
        pedido_id = _pedido_id(callback_context)
        if not pedido_id:
            return None
        key = callback_context.invocation_id + getattr(callback_context, "agent_name", "")
        started = self._started.pop(key, None)
        usage = llm_response.usage_metadata
        detail: dict[str, Any] = {
            "agente": getattr(callback_context, "agent_name", None),
            "modelo": llm_response.model_version or get_runtime().settings.extractor_model,
            "duracao_ms": round((time.perf_counter() - started) * 1000) if started else None,
        }
        if usage:
            detail["tokens"] = {
                "entrada": usage.prompt_token_count,
                "saida": usage.candidates_token_count,
                "total": usage.total_token_count,
            }
        if llm_response.error_code:
            detail["erro"] = f"{llm_response.error_code}: {llm_response.error_message}"
        await get_runtime().audit("chamada_modelo", detail, pedido_id)
        return None

    async def on_model_error_callback(self, *, callback_context, llm_request, error):
        pedido_id = _pedido_id(callback_context)
        if pedido_id:
            await get_runtime().audit("erro_modelo", {"erro": f"{type(error).__name__}: {error}"[:500]}, pedido_id)
        return None

    async def on_run_error_callback(self, *, invocation_context, error):
        pedido_id = invocation_context.session.state.get("pedido_id") if invocation_context.session else None
        if pedido_id:
            await get_runtime().audit("erro_execucao", {"erro": f"{type(error).__name__}: {error}"[:500]}, pedido_id)
        return None
