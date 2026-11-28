"""Per-system provisioning and revocation used by the workflow branches.

Each function handles exactly one system, so the workflow can run the four of
them as parallel branches (Guarantee 4). Inside a branch, independent resources
of the same system run concurrently, except cloud roles, which run one at a time
because the cloud has no idempotency key and relies on read-before-write.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from access_pipeline.errors import RetriesExhaustedError
from access_pipeline.policy.engine import SYSTEM_CHAT, SYSTEM_CLOUD, SYSTEM_EMAIL, SYSTEM_GITHUB
from access_pipeline.systems.chat import ChatClient
from access_pipeline.systems.cloud import CloudClient
from access_pipeline.systems.email import EmailClient
from access_pipeline.systems.github import GithubClient
from access_pipeline.systems.http import RetryPolicy, SystemsTransport


@dataclass
class SystemClients:
    transport: SystemsTransport
    email: EmailClient
    github: GithubClient
    chat: ChatClient
    cloud: CloudClient

    @classmethod
    def build(cls, transport: SystemsTransport) -> SystemClients:
        return cls(transport, EmailClient(transport), GithubClient(transport), ChatClient(transport), CloudClient(transport))


def _item(system: str, resource: str, outcome: str) -> dict[str, Any]:
    return {"acesso": f"{system}:{resource}", "sistema": system, "recurso": resource, "resultado": outcome}


async def provision(
    clients: SystemClients, system: str, resources: list[str], *, email: str, request_id: str, policy: RetryPolicy
) -> list[dict[str, Any]]:
    """Grant `resources` in `system` to `email`. Safe to call again with the same arguments."""
    if not resources:
        return []
    if system == SYSTEM_EMAIL:
        return [_item(system, email, await clients.email.ensure_account(email, policy))]
    if system == SYSTEM_GITHUB:
        outcomes = await asyncio.gather(*(clients.github.ensure_member(team, email, policy) for team in resources))
        return [_item(system, team, o) for team, o in zip(resources, outcomes, strict=True)]
    if system == SYSTEM_CHAT:
        outcomes = await asyncio.gather(*(clients.chat.ensure_member(ch, email, request_id, policy) for ch in resources))
        return [_item(system, ch, o) for ch, o in zip(resources, outcomes, strict=True)]
    if system == SYSTEM_CLOUD:
        results = []
        for role in resources:  # sequential on purpose: read-before-write per role
            results.append(_item(system, role, await clients.cloud.ensure_role(email, role, policy)))
        return results
    raise ValueError(f"unknown system {system}")


async def revoke(
    clients: SystemClients, system: str, *, email: str, scope: dict[str, list[str]], policy: RetryPolicy
) -> list[dict[str, Any]]:
    """Remove every access of `email` in `system`. Never touches another person's records."""
    if system == SYSTEM_EMAIL:
        if not await clients.email.has_account(email):
            return []
        return [_item(system, email, await clients.email.remove_account(email, policy))]

    if system == SYSTEM_GITHUB:
        teams = scope.get(SYSTEM_GITHUB, [])
        memberships = await asyncio.gather(*(clients.github.members(t) for t in teams))
        targets = [t for t, members in zip(teams, memberships, strict=True) if email in members]
        outcomes = await asyncio.gather(*(clients.github.remove_member(t, email, policy) for t in targets))
        return [_item(system, t, o) for t, o in zip(targets, outcomes, strict=True)]

    if system == SYSTEM_CHAT:
        channels = scope.get(SYSTEM_CHAT, [])
        records = await asyncio.gather(*(clients.chat.records(c) for c in channels))
        targets = [c for c, regs in zip(channels, records, strict=True) if any(r.get("email") == email for r in regs)]
        outcomes = await asyncio.gather(*(clients.chat.remove_member(c, email, policy) for c in targets))
        return [_item(system, c, o) for c, o in zip(targets, outcomes, strict=True)]

    if system == SYSTEM_CLOUD:
        results: list[dict[str, Any]] = []
        for _ in range(policy.max_attempts):
            current = await clients.cloud.assignments(email)
            if not current:
                return results
            for assignment in current:
                outcome = await clients.cloud.remove_assignment(assignment["id"], email, assignment["papel"], policy)
                if outcome == "removido":
                    results.append(_item(system, assignment["papel"], outcome))
        if await clients.cloud.assignments(email):
            raise RetriesExhaustedError(
                f"Ainda há papéis na nuvem para {email} após {policy.max_attempts} rodadas de remoção.",
                hint="Confira GET /nuvem/papeis?email=... e GET /admin/falhas.",
            )
        return results
    raise ValueError(f"unknown system {system}")
