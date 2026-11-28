"""Corporate e-mail: refuses duplicates with 409, so a retried create is harmless."""

from __future__ import annotations

from urllib.parse import quote

from access_pipeline.systems.http import RetryPolicy, SystemsTransport

SYSTEM = "email"


class EmailClient:
    def __init__(self, transport: SystemsTransport):
        self.transport = transport

    async def ensure_account(self, email: str, policy: RetryPolicy) -> str:
        """Create the account. 201 = created; 409 = it already exists (possibly from our own earlier attempt)."""
        response = await self.transport.write(
            system=SYSTEM,
            operation="criar_conta",
            target=email,
            method="POST",
            path="/email/contas",
            json={"email": email},
            ok=(201, 409),
            policy=policy,
        )
        if response.status_code == 201 or response.extensions.get("nimbus_attempts", 1) > 1:
            return "criado"
        return "ja_existia"

    async def remove_account(self, email: str, policy: RetryPolicy) -> str:
        """Delete the account. 204 = removed; 404 = nothing to remove (possibly removed by an earlier attempt)."""
        response = await self.transport.write(
            system=SYSTEM,
            operation="remover_conta",
            target=email,
            method="DELETE",
            path=f"/email/contas/{quote(email)}",
            ok=(204, 404),
            policy=policy,
        )
        return "removido" if response.status_code == 204 else "nao_encontrado"

    async def has_account(self, email: str) -> bool:
        data = await self.transport.read(SYSTEM, "listar_contas", "*", "/email/contas")
        return email in data.get("contas", [])
