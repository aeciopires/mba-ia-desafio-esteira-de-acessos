"""ADK plugin that exports agent, model and tool metrics to Prometheus."""

from __future__ import annotations

import time

from google.adk.plugins.base_plugin import BasePlugin

from access_pipeline.telemetry import ADK_AGENT_RUNS, ADK_MODEL_CALLS, ADK_MODEL_LATENCY, ADK_RUN_ERRORS, ADK_TOKENS, ADK_TOOL_CALLS


class MetricsPlugin(BasePlugin):
    def __init__(self, model_name: str) -> None:
        super().__init__(name="metrics_plugin")
        self.model_name = model_name
        self._started: dict[str, float] = {}

    def _key(self, callback_context) -> str:
        return callback_context.invocation_id + getattr(callback_context, "agent_name", "")

    async def before_agent_callback(self, *, agent, callback_context):
        ADK_AGENT_RUNS.labels(agent.name).inc()
        return None

    async def before_model_callback(self, *, callback_context, llm_request):
        self._started[self._key(callback_context)] = time.perf_counter()
        return None

    async def after_model_callback(self, *, callback_context, llm_response):
        agent = getattr(callback_context, "agent_name", "unknown")
        started = self._started.pop(self._key(callback_context), None)
        if started is not None:
            ADK_MODEL_LATENCY.labels(agent, self.model_name).observe(time.perf_counter() - started)
        ADK_MODEL_CALLS.labels(agent, self.model_name, "erro" if llm_response.error_code else "ok").inc()
        usage = llm_response.usage_metadata
        if usage:
            ADK_TOKENS.labels(agent, self.model_name, "entrada").inc(usage.prompt_token_count or 0)
            ADK_TOKENS.labels(agent, self.model_name, "saida").inc(usage.candidates_token_count or 0)
        return None

    async def on_model_error_callback(self, *, callback_context, llm_request, error):
        agent = getattr(callback_context, "agent_name", "unknown")
        self._started.pop(self._key(callback_context), None)
        ADK_MODEL_CALLS.labels(agent, self.model_name, "erro").inc()
        return None

    async def after_tool_callback(self, *, tool, tool_args, tool_context, result):
        ADK_TOOL_CALLS.labels(tool.name, "ok").inc()
        return None

    async def on_tool_error_callback(self, *, tool, tool_args, tool_context, error):
        ADK_TOOL_CALLS.labels(tool.name, "erro").inc()
        return None

    async def on_run_error_callback(self, *, invocation_context, error):
        ADK_RUN_ERRORS.labels(type(error).__name__).inc()
        return None
