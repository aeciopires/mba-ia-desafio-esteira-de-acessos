"""Internal GitHub: PUT membership is idempotent by nature, DELETE always answers 204."""

from __future__ import annotations

from urllib.parse import quote

from access_pipeline.systems.http import RetryPolicy, SystemsTransport

SYSTEM = "github"


class GithubClient:
    def __init__(self, transport: SystemsTransport):
        self.transport = transport

    async def ensure_member(self, team: str, email: str, policy: RetryPolicy) -> str:
        response = await self.transport.write(
            system=SYSTEM,
            operation="adicionar_membro",
            target=f"{team}:{email}",
            method="PUT",
            path=f"/github/times/{quote(team)}/membros/{quote(email)}",
            ok=(200,),
            policy=policy,
        )
        if response.json().get("ja_era_membro") and response.extensions.get("nimbus_attempts", 1) == 1:
            return "ja_existia"
        return "criado"

    async def members(self, team: str) -> list[str]:
        data = await self.transport.read(SYSTEM, "listar_membros", team, f"/github/times/{quote(team)}/membros")
        return data.get("membros", [])

    async def remove_member(self, team: str, email: str, policy: RetryPolicy) -> str:
        await self.transport.write(
            system=SYSTEM,
            operation="remover_membro",
            target=f"{team}:{email}",
            method="DELETE",
            path=f"/github/times/{quote(team)}/membros/{quote(email)}",
            ok=(204,),
            policy=policy,
        )
        return "removido"
