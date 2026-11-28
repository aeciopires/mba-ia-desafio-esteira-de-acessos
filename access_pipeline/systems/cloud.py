"""Cloud: every POST creates a new assignment and there is no idempotency key.

The only safe way to retry is "read before write": before each POST attempt we
list the person's assignments and only POST when the role is absent. When a POST
fails with 503/504/timeout we do not retry it blindly; we read again, because
the failed call may have applied the effect anyway (the `grava_e_falha` mode).
"""

from __future__ import annotations

import asyncio
from urllib.parse import quote

from access_pipeline.errors import RetriesExhaustedError
from access_pipeline.systems.http import RetryPolicy, SystemsTransport

SYSTEM = "nuvem"


class CloudClient:
    def __init__(self, transport: SystemsTransport):
        self.transport = transport

    async def assignments(self, email: str) -> list[dict]:
        data = await self.transport.read(SYSTEM, "listar_atribuicoes", email, "/nuvem/papeis", params={"email": email})
        return [a for a in data.get("atribuicoes", []) if a.get("email") == email]

    async def ensure_role(self, email: str, role: str, policy: RetryPolicy) -> str:
        posted = False
        for attempt in range(1, policy.max_attempts + 1):
            current = await self.assignments(email)
            if any(a.get("papel") == role for a in current):
                return "criado" if posted else "ja_existia"
            response = await self.transport.write(
                system=SYSTEM,
                operation="atribuir_papel",
                target=f"{email}:{role}",
                method="POST",
                path="/nuvem/papeis",
                json={"email": email, "papel": role},
                ok=(201,),
                policy=policy,
                attempt_offset=attempt - 1,
                single_attempt=True,
            )
            posted = True
            if response is not None:
                return "criado"
            await asyncio.sleep(policy.delay(attempt))
        # Last check: the final failed attempt may still have applied the effect.
        if any(a.get("papel") == role for a in await self.assignments(email)):
            return "criado"
        raise RetriesExhaustedError(
            f"nuvem não atribuiu o papel {role} a {email} após {policy.max_attempts} tentativas.",
            hint="A nuvem continua indisponível. Confira GET /admin/falhas ou aumente RETRY_MAX_ATTEMPTS.",
        )

    async def remove_assignment(self, assignment_id: str, email: str, role: str, policy: RetryPolicy) -> str:
        response = await self.transport.write(
            system=SYSTEM,
            operation="remover_atribuicao",
            target=f"{assignment_id}:{email}:{role}",
            method="DELETE",
            path=f"/nuvem/papeis/{quote(assignment_id)}",
            ok=(204, 404),
            policy=policy,
        )
        return "removido" if response.status_code == 204 else "nao_encontrado"
