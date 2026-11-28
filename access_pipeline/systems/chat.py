"""Chat: every POST creates a new record unless the Idempotency-Key header is sent.

We check the channel first (reads never fail) and then send the POST with a
deterministic Idempotency-Key, so every retry of the same request replays the
first record instead of creating another one.
"""

from __future__ import annotations

from urllib.parse import quote

from access_pipeline.systems.http import RetryPolicy, SystemsTransport

SYSTEM = "chat"


def idempotency_key(request_id: str, channel: str, email: str) -> str:
    return f"pedido:{request_id}:canal:{channel}:{email}"


class ChatClient:
    def __init__(self, transport: SystemsTransport):
        self.transport = transport

    async def records(self, channel: str) -> list[dict]:
        data = await self.transport.read(SYSTEM, "listar_membros", channel, f"/chat/canais/{quote(channel)}/membros")
        return data.get("registros", [])

    async def is_member(self, channel: str, email: str) -> bool:
        return any(r.get("email") == email for r in await self.records(channel))

    async def ensure_member(self, channel: str, email: str, request_id: str, policy: RetryPolicy) -> str:
        if await self.is_member(channel, email):
            return "ja_existia"
        await self.transport.write(
            system=SYSTEM,
            operation="adicionar_membro",
            target=f"{channel}:{email}",
            method="POST",
            path=f"/chat/canais/{quote(channel)}/membros",
            json={"email": email},
            headers={"Idempotency-Key": idempotency_key(request_id, channel, email)},
            ok=(200, 201),
            policy=policy,
        )
        # 200 is the replay of a record created by an earlier attempt with our own key: still ours.
        return "criado"

    async def remove_member(self, channel: str, email: str, policy: RetryPolicy) -> str:
        await self.transport.write(
            system=SYSTEM,
            operation="remover_membro",
            target=f"{channel}:{email}",
            method="DELETE",
            path=f"/chat/canais/{quote(channel)}/membros/{quote(email)}",
            ok=(204,),
            policy=policy,
        )
        return "removido"
