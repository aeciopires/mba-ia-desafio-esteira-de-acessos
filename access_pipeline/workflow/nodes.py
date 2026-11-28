"""Code nodes of the access workflow.

Everything here is deterministic. The only non-deterministic step (reading the
HR text) is the extractor LlmAgent, wired between `receive_request` /
`ask_hr` and `validate_request` in graph.py.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.events import RequestInput
from google.adk.events.event import Event
from google.adk.workflow import node

from access_pipeline.agents.extractor import EXTRACTED_STATE_KEY
from access_pipeline.agents.prompts import build_extractor_input, format_catalog
from access_pipeline.logging_setup import current_request_id
from access_pipeline.policy.engine import (
    SYSTEM_CHAT,
    SYSTEM_CLOUD,
    SYSTEM_EMAIL,
    SYSTEM_GITHUB,
    AccessPlan,
    compute_access_plan,
    revocation_scope,
)
from access_pipeline.runtime import get_runtime
from access_pipeline.systems.provisioning import provision, revoke
from access_pipeline.telemetry import PIPELINE_ACCESS_CHANGES, PIPELINE_APPROVALS, PIPELINE_BRANCH_DURATION, PIPELINE_QUESTIONS
from access_pipeline.workflow.validation import validate_extracted

logger = logging.getLogger(__name__)

ROUTE_ASK = "ask"
ROUTE_RETRY = "retry"
ROUTE_ADMISSION = "admissao"
ROUTE_OFFBOARDING = "desligamento"

PENDING_MISSING_DATA = "dado_faltante"
PENDING_APPROVAL = "aprovacao"


def _bind_request(ctx) -> str:
    """Make the pedido id visible to logs and to the audit observers of this task."""
    pedido_id = ctx.state.get("pedido_id")
    current_request_id.set(pedido_id)
    return pedido_id


# --- intake ---------------------------------------------------------------------


async def receive_request(ctx, node_input: str) -> str:
    """Store the HR text, load the directory catalog via MCP and build the extractor input."""
    _bind_request(ctx)
    rt = get_runtime()
    teams = await rt.directory.list_teams()
    roles, levels = await rt.directory.list_roles()
    ctx.state["request_text"] = node_input
    ctx.state["dialog"] = []
    ctx.state["extraction_attempts"] = 0
    ctx.state["directory_catalog"] = format_catalog(teams, roles, levels)
    return build_extractor_input(node_input, [])


async def validate_request(ctx, node_input: Any) -> Event:
    """Check what the agent extracted against the directory (MCP) and decide the next step."""
    _bind_request(ctx)
    rt = get_runtime()
    extracted = ctx.state.get(EXTRACTED_STATE_KEY)
    attempts = int(ctx.state.get("extraction_attempts", 0)) + 1
    ctx.state["extraction_attempts"] = attempts
    dialog = list(ctx.state.get("dialog", []))

    if not isinstance(extracted, dict):
        await rt.audit("extracao_vazia", {"tentativa": attempts, "saida_do_modelo": extracted})
        if attempts < rt.settings.extractor_max_attempts:
            return Event(output=build_extractor_input(ctx.state["request_text"], dialog), route=ROUTE_RETRY)
        extracted = {}

    ctx.state[EXTRACTED_STATE_KEY] = None  # consumed; a new extraction must produce a fresh value
    ctx.state["last_extracted"] = extracted
    await rt.audit("pedido_extraido", {"pedido_estruturado": extracted, "tentativa": attempts})

    result = await validate_extracted(extracted, rt.directory)
    if result.request is None:
        PIPELINE_QUESTIONS.labels(result.problems[0] if result.problems else "desconhecido").inc()
        return Event(
            output={"pergunta": result.question, "n": len(dialog), "problemas": result.problems},
            route=ROUTE_ASK,
        )

    ctx.state["request"] = result.request
    ctx.state["extraction_attempts"] = 0
    await rt.audit("pedido_validado", {"pedido": result.request})
    return Event(output=result.request, route=result.request["tipo"])


@node(rerun_on_resume=True)
async def ask_hr(ctx, node_input: dict) -> AsyncGenerator[Any, None]:
    """Pause this branch until HR answers; then hand the full dialog back to the extractor."""
    pedido_id = _bind_request(ctx)
    rt = get_runtime()
    interrupt_id = f"rh-{pedido_id[:8]}-{node_input['n'] + 1}"
    answer = ctx.resume_inputs.get(interrupt_id)
    if answer is None:
        await rt.audit(
            "pergunta_rh", {"pendencia_id": interrupt_id, "pergunta": node_input["pergunta"], "problemas": node_input["problemas"]}
        )
        yield RequestInput(
            interrupt_id=interrupt_id,
            message=node_input["pergunta"],
            payload={"tipo": PENDING_MISSING_DATA, "problemas": node_input["problemas"]},
        )
        return
    text = answer.get("texto") if isinstance(answer, dict) else str(answer)
    await rt.audit("resposta_rh", {"pendencia_id": interrupt_id, "resposta": text})
    dialog = list(ctx.state.get("dialog", [])) + [{"pergunta": node_input["pergunta"], "resposta": text or ""}]
    ctx.state["dialog"] = dialog
    ctx.state["extraction_attempts"] = 0
    yield build_extractor_input(ctx.state["request_text"], dialog)


# --- admission --------------------------------------------------------------------


async def apply_policy(ctx, node_input: dict) -> dict:
    """Guarantee 1: the access list comes from politica.json, computed in code."""
    _bind_request(ctx)
    rt = get_runtime()
    request = ctx.state["request"]
    plan = compute_access_plan(rt.policy, email=request["email"], team=request["time"], level=request["nivel"])
    ctx.state["plan"] = plan.to_dict()
    await rt.audit("politica_aplicada", plan.to_dict())
    return plan.to_dict()


async def _provision_branch(ctx, system: str) -> dict:
    _bind_request(ctx)
    rt = get_runtime()
    plan = AccessPlan.from_dict(ctx.state["plan"])
    started = time.perf_counter()
    results = await provision(
        rt.clients, system, plan.by_system(system), email=plan.email, request_id=ctx.state["pedido_id"], policy=rt.admission_retry
    )
    PIPELINE_BRANCH_DURATION.labels(system, "provisionar").observe(time.perf_counter() - started)
    for item in results:
        PIPELINE_ACCESS_CHANGES.labels(system, "criar", item["resultado"]).inc()
    await rt.audit("ramo_concluido", {"sistema": system, "acao": "provisionar", "resultados": results})
    return {"sistema": system, "resultados": results}


async def provision_email(ctx, node_input: dict) -> dict:
    return await _provision_branch(ctx, SYSTEM_EMAIL)


async def provision_github(ctx, node_input: dict) -> dict:
    return await _provision_branch(ctx, SYSTEM_GITHUB)


async def provision_chat(ctx, node_input: dict) -> dict:
    return await _provision_branch(ctx, SYSTEM_CHAT)


async def provision_cloud(ctx, node_input: dict) -> dict:
    return await _provision_branch(ctx, SYSTEM_CLOUD)


@node(rerun_on_resume=True)
async def approval_gate(ctx, node_input: dict) -> AsyncGenerator[Any, None]:
    """Guarantee 2: sensitive accesses wait for the team manager; only this branch pauses."""
    pedido_id = _bind_request(ctx)
    rt = get_runtime()
    plan = AccessPlan.from_dict(ctx.state["plan"])
    if not plan.sensitive:
        yield {"decisao": "nao_necessaria", "resultados": []}
        return

    request = ctx.state["request"]
    interrupt_id = f"aprovacao-{pedido_id[:8]}"
    answer = ctx.resume_inputs.get(interrupt_id)
    sensitive_labels = [a.label() for a in plan.sensitive]
    if answer is None:
        await rt.audit(
            "aprovacao_solicitada", {"pendencia_id": interrupt_id, "gestor": request.get("gestor"), "acessos_sensiveis": sensitive_labels}
        )
        gestor = request.get("gestor") or {}
        yield RequestInput(
            interrupt_id=interrupt_id,
            message=(
                f"{gestor.get('nome', 'Gestor do time')}, aprova os acessos sensíveis de {request['pessoa']} "
                f'({", ".join(sensitive_labels)})? Responda {{"aprovado": true}} ou {{"aprovado": false}}.'
            ),
            payload={"tipo": PENDING_APPROVAL, "gestor": gestor, "acessos_sensiveis": sensitive_labels, "time": request["time"]},
        )
        return

    approved = bool(answer.get("aprovado")) if isinstance(answer, dict) else False
    decision = "aprovado" if approved else "recusado"
    PIPELINE_APPROVALS.labels(decision).inc()
    await rt.audit(
        "decisao_gestor",
        {"pendencia_id": interrupt_id, "gestor": request.get("gestor"), "decisao": decision, "acessos_sensiveis": sensitive_labels},
    )
    if not approved:
        yield {"decisao": decision, "resultados": [], "recusados": sensitive_labels}
        return

    systems = sorted({a.system for a in plan.sensitive})
    batches = await asyncio.gather(
        *(
            provision(rt.clients, s, plan.by_system(s, sensitive=True), email=plan.email, request_id=pedido_id, policy=rt.admission_retry)
            for s in systems
        )
    )
    results = [item for batch in batches for item in batch]
    for item in results:
        PIPELINE_ACCESS_CHANGES.labels(item["sistema"], "criar", item["resultado"]).inc()
    await rt.audit("ramo_concluido", {"sistema": "sensiveis", "acao": "provisionar", "resultados": results})
    yield {"decisao": decision, "resultados": results}


# --- offboarding ------------------------------------------------------------------


async def _revoke_branch(ctx, system: str) -> dict:
    _bind_request(ctx)
    rt = get_runtime()
    request = ctx.state["request"]
    started = time.perf_counter()
    results = await revoke(rt.clients, system, email=request["email"], scope=revocation_scope(rt.policy), policy=rt.offboarding_retry)
    PIPELINE_BRANCH_DURATION.labels(system, "revogar").observe(time.perf_counter() - started)
    for item in results:
        PIPELINE_ACCESS_CHANGES.labels(system, "revogar", item["resultado"]).inc()
    await rt.audit("ramo_concluido", {"sistema": system, "acao": "revogar", "resultados": results})
    return {"sistema": system, "resultados": results}


async def revoke_email(ctx, node_input: dict) -> dict:
    return await _revoke_branch(ctx, SYSTEM_EMAIL)


async def revoke_github(ctx, node_input: dict) -> dict:
    return await _revoke_branch(ctx, SYSTEM_GITHUB)


async def revoke_chat(ctx, node_input: dict) -> dict:
    return await _revoke_branch(ctx, SYSTEM_CHAT)


async def revoke_cloud(ctx, node_input: dict) -> dict:
    return await _revoke_branch(ctx, SYSTEM_CLOUD)


# --- finalization -------------------------------------------------------------------


async def finalize(ctx, node_input: dict) -> dict:
    """Runs after the join: every branch has finished. Persist the outcome of the request."""
    pedido_id = _bind_request(ctx)
    rt = get_runtime()
    request = ctx.state["request"]
    created: list[str] = []
    revoked: list[str] = []
    refused: list[str] = []
    decision = None
    for output in (node_input or {}).values():
        if not isinstance(output, dict):
            continue
        decision = output.get("decisao", decision)
        refused.extend(output.get("recusados", []))
        for item in output.get("resultados", []):
            if item["resultado"] in ("criado", "ja_existia"):
                created.append(item["acesso"])
            elif item["resultado"] in ("removido", "nao_encontrado"):
                revoked.append(item["acesso"])
    summary = {
        "tipo": request["tipo"],
        "criados": sorted(set(created)),
        "revogados": sorted(set(revoked)),
        "sensiveis_recusados": refused,
        "decisao_gestor": decision,
    }
    ctx.state["outcome"] = summary
    await rt.store.update_request(pedido_id, criados=summary["criados"], revogados=summary["revogados"])
    await rt.audit("pedido_concluido", summary)
    return summary
