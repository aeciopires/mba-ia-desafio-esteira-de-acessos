"""FastAPI application: the API contract of the challenge plus health, metrics and Swagger."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from google.adk.apps import App, ResumabilityConfig
from google.adk.runners import Runner
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from access_pipeline.agents.extractor import build_extractor
from access_pipeline.api.schemas import AnswerRequest, ErrorBody, Health, OpenRequest, RequestView, TrailItem
from access_pipeline.api.service import InvalidAnswerError, NotFoundError, PendingConflictError, PipelineService
from access_pipeline.config import ROOT_DIR, Settings, get_settings
from access_pipeline.errors import MissingApiKeyError, PipelineError
from access_pipeline.logging_setup import setup_logging
from access_pipeline.plugins.audit_plugin import AuditPlugin
from access_pipeline.plugins.metrics_plugin import MetricsPlugin
from access_pipeline.runtime import build_runtime, set_runtime
from access_pipeline.telemetry import PIPELINE_PENDING, instrument_fastapi, setup_tracing
from access_pipeline.version import __version__
from access_pipeline.workflow.graph import WORKFLOW_NAME, build_workflow

logger = logging.getLogger(__name__)

DESCRIPTION = """
API da **esteira de acessos da Nimbus**. O RH escreve o pedido em português; um agente (Google ADK + Gemini)
extrai o pedido estruturado, o diretório é consultado por MCP, a política decide os acessos em código e os
quatro sistemas são atendidos em paralelo, uma vez só, com aprovação do gestor para o que é sensível.

### Como testar por aqui
1. `POST /pedidos` com um dos exemplos (botão *Try it out*).
2. Se a resposta vier com `situacao = aguardando_resposta`, copie `pendencia.id` e chame
   `POST /pedidos/{pedido_id}/respostas` com `{"texto": "..."}` (dado faltante) ou `{"aprovado": true|false}` (aprovação).
3. Consulte `GET /pedidos/{pedido_id}` e a trilha em `GET /pedidos/{pedido_id}/trilha`.
"""


def check_api_key(settings: Settings) -> None:
    if settings.offline_model:
        logger.warning("EXTRACTOR_MODEL=offline-rules: usando o modelo determinístico de testes, sem Gemini.")
        return
    if not os.environ.get("GOOGLE_API_KEY"):
        raise MissingApiKeyError(
            "GOOGLE_API_KEY não está definida.",
            hint="Copie .env.example para .env e preencha GOOGLE_API_KEY com a chave do Google AI Studio.",
        )


async def check_dependencies(settings: Settings) -> dict[str, str]:
    """Reachability of the Nimbus systems and directory (warning only: services may start in any order)."""
    result: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=3) as client:
        try:
            response = await client.get(f"{settings.nimbus_systems_url.rstrip('/')}/admin/falhas")
            result["sistemas"] = "ok" if response.status_code == 200 else f"HTTP {response.status_code}"
        except httpx.HTTPError as error:
            result["sistemas"] = f"indisponível ({type(error).__name__})"
        try:
            # Any HTTP answer means the MCP server is listening (a bare GET is not a valid MCP call).
            await client.get(settings.nimbus_directory_url)
            result["diretorio"] = "ok"
        except httpx.HTTPError as error:
            result["diretorio"] = f"indisponível ({type(error).__name__})"
    return result


def create_app(settings: Settings | None = None) -> FastAPI:
    load_dotenv(ROOT_DIR / ".env", override=False)
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_format)
    setup_tracing(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        check_api_key(settings)
        runtime = build_runtime(settings)
        await runtime.store.init()
        set_runtime(runtime)
        for tipo, total in (await runtime.store.count_pending()).items():
            PIPELINE_PENDING.labels(tipo).set(total)

        extractor = build_extractor(settings)
        workflow = build_workflow(extractor, extractor_attempts=settings.extractor_max_attempts)
        adk_app = App(
            name=WORKFLOW_NAME,
            root_agent=workflow,
            plugins=[AuditPlugin(), MetricsPlugin(settings.extractor_model)],
            resumability_config=ResumabilityConfig(is_resumable=True),
        )
        sessions = SqliteSessionService(str(settings.sessions_db_path))
        runner = Runner(app=adk_app, session_service=sessions)
        app.state.service = PipelineService(runtime, runner, sessions)
        app.state.settings = settings

        deps = await check_dependencies(settings)
        for name, state in deps.items():
            if state != "ok":
                hint = "uv run nimbus-sistemas" if name == "sistemas" else "uv run nimbus-diretorio"
                logger.warning("[E-DEPENDENCY] %s %s. Suba com `%s` antes de abrir pedidos.", name, state, hint)
        logger.info(
            "Esteira de acessos %s pronta em http://%s:%s (modelo %s, dados em %s)",
            __version__,
            settings.api_host,
            settings.api_port,
            settings.extractor_model,
            settings.var_dir,
        )
        try:
            yield
        finally:
            await runtime.clients.transport.aclose()
            await runner.close()
            set_runtime(None)

    app = FastAPI(
        title="Esteira de acessos da Nimbus",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        openapi_tags=[
            {"name": "pedidos", "description": "Contrato do desafio."},
            {"name": "operacao", "description": "Saúde, prontidão e métricas."},
        ],
    )
    instrument_fastapi(app, settings)

    @app.exception_handler(NotFoundError)
    async def not_found(_: Request, error: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content=error.to_dict())

    @app.exception_handler(PendingConflictError)
    async def conflict(_: Request, error: PendingConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content=error.to_dict())

    @app.exception_handler(InvalidAnswerError)
    async def invalid_answer(_: Request, error: InvalidAnswerError) -> JSONResponse:
        return JSONResponse(status_code=422, content=error.to_dict())

    @app.exception_handler(PipelineError)
    async def pipeline_error(_: Request, error: PipelineError) -> JSONResponse:
        logger.error("%s", error)
        return JSONResponse(status_code=500, content=error.to_dict())

    errors = {404: {"model": ErrorBody, "description": "Pedido não existe."}}

    @app.post(
        "/pedidos",
        status_code=status.HTTP_201_CREATED,
        response_model=RequestView,
        tags=["pedidos"],
        summary="Abrir um pedido",
        responses={422: {"description": "Corpo inválido."}},
    )
    async def open_request(body: OpenRequest, request: Request) -> dict:
        return await request.app.state.service.open_request(body.texto)

    @app.post(
        "/pedidos/{pedido_id}/respostas",
        response_model=RequestView,
        tags=["pedidos"],
        summary="Responder uma pendência",
        responses={
            **errors,
            409: {"model": ErrorBody, "description": "Não existe pendência com esse id nesse pedido."},
            422: {"model": ErrorBody, "description": "Resposta em formato inválido para o tipo de pendência."},
        },
    )
    async def answer(pedido_id: str, body: AnswerRequest, request: Request) -> dict:
        return await request.app.state.service.answer(pedido_id, body.pendencia_id, body.resposta)

    @app.get("/pedidos/{pedido_id}", response_model=RequestView, tags=["pedidos"], summary="Consultar um pedido", responses=errors)
    async def get_request(pedido_id: str, request: Request) -> dict:
        return await request.app.state.service.view(pedido_id)

    @app.get(
        "/pedidos/{pedido_id}/trilha",
        response_model=list[TrailItem],
        tags=["pedidos"],
        summary="Consultar a trilha de auditoria",
        responses=errors,
    )
    async def get_trail(pedido_id: str, request: Request) -> list:
        return await request.app.state.service.trail(pedido_id)

    @app.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    @app.get("/health", response_model=Health, tags=["operacao"], summary="Liveness")
    async def health() -> dict:
        return {"status": "ok", "versao": __version__}

    @app.get("/ready", response_model=Health, tags=["operacao"], summary="Prontidão: sistemas e diretório alcançáveis")
    async def ready(request: Request) -> JSONResponse:
        deps = await check_dependencies(request.app.state.settings)
        ok = all(v == "ok" for v in deps.values())
        return JSONResponse(
            status_code=200 if ok else 503, content={"status": "ok" if ok else "degradado", "versao": __version__, "dependencias": deps}
        )

    @app.get("/metrics", tags=["operacao"], summary="Métricas Prometheus", response_class=PlainTextResponse)
    async def metrics() -> PlainTextResponse:
        return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app
