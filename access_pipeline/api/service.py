"""Drives the ADK Runner for the API: open a request, answer a pause, read state.

Each API call runs the workflow until it either finishes or pauses on a
RequestInput (a human answer). A pause is persisted (ADK session in SQLite plus
our `requests` table), so an answer can resume it even after an API restart.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from google.adk.runners import Runner
from google.adk.sessions.base_session_service import BaseSessionService
from google.genai import types

from access_pipeline.errors import PipelineError, WorkflowError, describe_model_exception
from access_pipeline.logging_setup import current_request_id
from access_pipeline.runtime import Runtime
from access_pipeline.telemetry import PIPELINE_PENDING, PIPELINE_REQUESTS, PIPELINE_REQUESTS_OPENED
from access_pipeline.workflow.graph import WORKFLOW_NAME
from access_pipeline.workflow.nodes import PENDING_APPROVAL, PENDING_MISSING_DATA

logger = logging.getLogger(__name__)

USER_ID = "rh"
REQUEST_INPUT_CALL = "adk_request_input"

STATUS_WAITING = "aguardando_resposta"
STATUS_DONE = "concluido"
STATUS_FAILED = "falhou"


class InvalidAnswerError(PipelineError):
    code = "E-INVALID-ANSWER"


class PendingConflictError(PipelineError):
    code = "E-PENDING-MISMATCH"


class NotFoundError(PipelineError):
    code = "E-REQUEST-NOT-FOUND"


def _public_request(state: dict[str, Any]) -> dict[str, Any] | None:
    """The `pedido` field of the API: validated request, or the latest partial extraction."""
    source = state.get("request") or state.get("last_extracted")
    if not source:
        return None
    data: dict[str, Any] = {"tipo": source.get("tipo"), "pessoa": source.get("pessoa")}
    if source.get("tipo") == "desligamento":
        if state.get("request"):
            data["email"] = source.get("email")
        return data
    data.update(time=source.get("time"), cargo=source.get("cargo"), nivel=source.get("nivel"))
    if state.get("request"):
        data["email"] = source.get("email")
    return data


class PipelineService:
    def __init__(self, runtime: Runtime, runner: Runner, sessions: BaseSessionService):
        self.runtime = runtime
        self.runner = runner
        self.sessions = sessions
        self._locks: dict[str, asyncio.Lock] = {}

    def _lock(self, pedido_id: str) -> asyncio.Lock:
        return self._locks.setdefault(pedido_id, asyncio.Lock())

    # --- public operations --------------------------------------------------------

    async def open_request(self, text: str) -> dict[str, Any]:
        pedido_id = str(uuid.uuid4())
        current_request_id.set(pedido_id)
        PIPELINE_REQUESTS_OPENED.inc()
        await self.sessions.create_session(app_name=WORKFLOW_NAME, user_id=USER_ID, session_id=pedido_id, state={"pedido_id": pedido_id})
        await self.runtime.store.create_request(pedido_id, pedido_id, text)
        await self.runtime.audit("pedido_recebido", {"texto": text}, pedido_id)
        message = types.Content(role="user", parts=[types.Part(text=text)])
        async with self._lock(pedido_id):
            await self._run(pedido_id, message)
        return await self.view(pedido_id)

    async def answer(self, pedido_id: str, pendencia_id: str, resposta: dict[str, Any]) -> dict[str, Any]:
        current_request_id.set(pedido_id)
        record = await self.runtime.store.get_request(pedido_id)
        if record is None:
            raise NotFoundError(f"Pedido {pedido_id} não existe.")
        async with self._lock(pedido_id):
            pending = await self.runtime.store.claim_pending(pedido_id, pendencia_id)
            if pending is None:
                await self.runtime.audit(
                    "resposta_rejeitada", {"pendencia_id": pendencia_id, "motivo": "pendência inexistente ou já respondida"}, pedido_id
                )
                raise PendingConflictError(
                    f"Não existe pendência {pendencia_id} aberta no pedido {pedido_id}.",
                    hint="Consulte GET /pedidos/{pedido_id} para ver a pendência atual.",
                )
            try:
                payload = self._validate_answer(pending, resposta)
            except InvalidAnswerError:
                await self.runtime.store.restore_pending(pedido_id, pending)
                raise
            PIPELINE_PENDING.labels(pending["tipo"]).dec()
            part = types.Part(function_response=types.FunctionResponse(id=pendencia_id, name=REQUEST_INPUT_CALL, response=payload))
            message = types.Content(role="user", parts=[part])
            await self._run(pedido_id, message, invocation_id=record.get("invocation_id"))
        return await self.view(pedido_id)

    async def view(self, pedido_id: str) -> dict[str, Any]:
        record = await self.runtime.store.get_request(pedido_id)
        if record is None:
            raise NotFoundError(f"Pedido {pedido_id} não existe.")
        return {
            "pedido_id": pedido_id,
            "situacao": record["situacao"],
            "pendencia": record.get("pendencia"),
            "pedido": record.get("pedido"),
            "acessos": {"criados": record.get("criados") or [], "revogados": record.get("revogados") or []},
            **({"erro": record["erro"]} if record.get("erro") and record["situacao"] == STATUS_FAILED else {}),
        }

    async def trail(self, pedido_id: str) -> list[dict[str, Any]]:
        if await self.runtime.store.get_request(pedido_id) is None:
            raise NotFoundError(f"Pedido {pedido_id} não existe.")
        return await self.runtime.store.list_events(pedido_id)

    # --- internals -----------------------------------------------------------------

    @staticmethod
    def _validate_answer(pending: dict[str, Any], resposta: dict[str, Any]) -> dict[str, Any]:
        if pending["tipo"] == PENDING_APPROVAL:
            if not isinstance(resposta.get("aprovado"), bool):
                raise InvalidAnswerError(
                    'A resposta de uma aprovação deve ser {"aprovado": true} ou {"aprovado": false}.',
                    hint="Envie o campo aprovado como booleano.",
                )
            return {"aprovado": resposta["aprovado"]}
        texto = resposta.get("texto")
        if not isinstance(texto, str) or not texto.strip():
            raise InvalidAnswerError(
                'A resposta a um dado faltante deve ser {"texto": "..."} com o dado pedido.',
                hint="Envie o campo texto com a resposta do RH.",
            )
        return {"texto": texto.strip()}

    async def _run(self, pedido_id: str, message: types.Content, invocation_id: str | None = None) -> None:
        pause: dict[str, Any] | None = None
        error: dict[str, Any] | None = None
        event_error: PipelineError | None = None
        try:
            async for event in self.runner.run_async(
                user_id=USER_ID, session_id=pedido_id, new_message=message, invocation_id=invocation_id
            ):
                invocation_id = event.invocation_id or invocation_id
                if event.long_running_tool_ids:
                    for call in event.get_function_calls():
                        if call.name == REQUEST_INPUT_CALL and call.id in event.long_running_tool_ids:
                            pause = self._pending_from_call(call.id, call.args or {})
                if event.error_code or event.error_message:
                    # A failed attempt may still be retried by the node's RetryConfig, so this is only
                    # a candidate error: it counts only if the run ends without concluding or pausing.
                    event_error = self._event_error(event.error_code, event.error_message)
                    logger.warning("pedido %s: erro transitório do ADK [%s] %s", pedido_id, event_error.code, event_error.message)
        except PipelineError as exc:
            logger.error("pedido %s falhou: %s", pedido_id, exc)
            error = exc.to_dict()
        except Exception as exc:  # noqa: BLE001 - every failure must end in a readable status
            pipeline_error = self._unwrap(exc)
            logger.exception("pedido %s falhou: %s", pedido_id, pipeline_error)
            error = pipeline_error.to_dict()

        session = await self.sessions.get_session(app_name=WORKFLOW_NAME, user_id=USER_ID, session_id=pedido_id)
        state = dict(session.state) if session else {}
        public = _public_request(state)
        tipo = (public or {}).get("tipo") or "desconhecido"

        if error is None and pause is not None:
            await self.runtime.store.update_request(
                pedido_id, situacao=STATUS_WAITING, pendencia=pause, pedido=public, invocation_id=invocation_id
            )
            PIPELINE_PENDING.labels(pause["tipo"]).inc()
            logger.info("pedido %s aguardando resposta (%s): %s", pedido_id, pause["tipo"], pause["mensagem"])
            await self.runtime.audit("pedido_pausado", {"pendencia": pause}, pedido_id)
        elif error is None and state.get("outcome"):
            await self.runtime.store.update_request(
                pedido_id, situacao=STATUS_DONE, pendencia=None, pedido=public, invocation_id=invocation_id
            )
            PIPELINE_REQUESTS.labels(tipo, STATUS_DONE).inc()
            logger.info("pedido %s concluído: %s", pedido_id, state.get("outcome"))
        else:
            if error is None and event_error is not None:
                error = event_error.to_dict()
            error = error or {
                "codigo": "E-WORKFLOW-INCOMPLETE",
                "erro": "O fluxo terminou sem concluir nem pausar.",
                "dica": "Veja a trilha do pedido e os logs da API.",
            }
            await self.runtime.store.update_request(
                pedido_id, situacao=STATUS_FAILED, pendencia=None, pedido=public, erro=error, invocation_id=invocation_id
            )
            PIPELINE_REQUESTS.labels(tipo, STATUS_FAILED).inc()
            logger.error("pedido %s falhou: [%s] %s %s", pedido_id, error.get("codigo"), error.get("erro"), error.get("dica", ""))
            await self.runtime.audit("pedido_falhou", error, pedido_id)

    def _event_error(self, code: str | None, message: str | None) -> PipelineError:
        """Translate an ADK error event (code + message) into a PipelineError with a hint."""
        text = f"{code or 'ERROR'}: {message or ''}"
        lowered = text.lower()
        model_markers = ("resource_exhausted", "429", "quota", "unavailable", "503", "api key", "api_key", "permission_denied", "model")
        if any(marker in lowered for marker in model_markers):
            return describe_model_exception(RuntimeError(text), self.runtime.settings.extractor_model)
        return WorkflowError(
            f"O workflow do ADK reportou um erro ({code or 'ERROR'}).",
            hint="Veja a causa e a trilha do pedido (GET /pedidos/{id}/trilha) e os logs da API.",
            details={"causa": text[:500]},
        )

    def _unwrap(self, exc: BaseException) -> PipelineError:
        """Find a PipelineError in the cause chain or describe a model failure."""
        seen: BaseException | None = exc
        while seen is not None:
            if isinstance(seen, PipelineError):
                return seen
            if isinstance(seen, BaseExceptionGroup):
                for inner in seen.exceptions:
                    found = self._unwrap(inner)
                    if not isinstance(found, PipelineError) or found.code != "E-GEMINI-ERROR":
                        return found
            seen = seen.__cause__ or seen.__context__
        return describe_model_exception(exc, self.runtime.settings.extractor_model)

    @staticmethod
    def _pending_from_call(call_id: str, args: dict[str, Any]) -> dict[str, Any]:
        payload = args.get("payload") or {}
        pending: dict[str, Any] = {
            "id": call_id,
            "tipo": payload.get("tipo", PENDING_MISSING_DATA),
            "mensagem": args.get("message") or "",
        }
        if pending["tipo"] == PENDING_APPROVAL:
            pending["gestor"] = payload.get("gestor")
            pending["acessos_sensiveis"] = payload.get("acessos_sensiveis", [])
            pending["time"] = payload.get("time")
        else:
            pending["problemas"] = payload.get("problemas", [])
        return pending
