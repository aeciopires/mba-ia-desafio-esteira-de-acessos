"""Client for the Nimbus company directory, reachable only through MCP.

The directory data file is never opened by this project: every lookup is an MCP
tool call to the read-only server, which logs it in `var/diretorio-consultas.log`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from access_pipeline.errors import DirectoryUnavailableError

logger = logging.getLogger(__name__)

# Observer called after every directory query: (tool, arguments, result, duration_s, error)
QueryObserver = Callable[[str, dict[str, Any], dict[str, Any] | None, float, str | None], Awaitable[None] | None]


class DirectoryClient:
    """Thin async wrapper over the directory MCP tools."""

    def __init__(self, url: str, *, attempts: int = 3, timeout_s: float = 15.0):
        self.url = url
        self.attempts = attempts
        self.timeout_s = timeout_s
        self.observers: list[QueryObserver] = []

    async def _call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        last_error: BaseException | None = None
        for attempt in range(1, self.attempts + 1):
            started = time.perf_counter()
            try:
                result = await asyncio.wait_for(self._call_once(tool, arguments), timeout=self.timeout_s)
            except Exception as error:  # noqa: BLE001 - every transport error is retried, then reported
                last_error = error
                logger.warning("directory call %s failed (attempt %d/%d): %r", tool, attempt, self.attempts, error)
                await self._notify(tool, arguments, None, time.perf_counter() - started, repr(error))
                if attempt < self.attempts:
                    await asyncio.sleep(0.3 * attempt)
                continue
            await self._notify(tool, arguments, result, time.perf_counter() - started, None)
            return result
        raise DirectoryUnavailableError(
            f"Não foi possível consultar o diretório da Nimbus em {self.url} (ferramenta {tool}).",
            hint="Confira se `uv run nimbus-diretorio` está no ar e se NIMBUS_DIRETORIO_URL termina em /mcp.",
            details={"causa": repr(last_error)[:500]},
        )

    async def _call_once(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        async with streamablehttp_client(self.url) as (read, write, _), ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, arguments)
        if result.isError:
            text = " ".join(getattr(c, "text", "") for c in result.content)
            raise RuntimeError(f"tool {tool} returned an error: {text}")
        if result.structuredContent is not None:
            data = result.structuredContent
            # FastMCP wraps non-object returns in {"result": ...}
            if set(data) == {"result"} and isinstance(data["result"], dict):
                return data["result"]
            return data
        text = "".join(getattr(c, "text", "") for c in result.content)
        return json.loads(text) if text else {}

    async def _notify(self, tool: str, args: dict[str, Any], result: dict[str, Any] | None, duration: float, error: str | None) -> None:
        for observer in self.observers:
            try:
                outcome = observer(tool, args, result, duration, error)
                if asyncio.iscoroutine(outcome):
                    await outcome
            except Exception:  # pragma: no cover - observers must not break lookups
                logger.exception("directory observer failed")

    # --- tools -----------------------------------------------------------------

    async def list_teams(self) -> list[dict[str, Any]]:
        return (await self._call("listar_times", {})).get("times", [])

    async def get_team(self, name_or_id: str) -> dict[str, Any] | None:
        data = await self._call("consultar_time", {"nome_ou_id": name_or_id})
        return data if data.get("encontrado") else None

    async def list_roles(self) -> tuple[list[dict[str, Any]], list[str]]:
        data = await self._call("listar_cargos", {})
        return data.get("cargos", []), data.get("niveis", [])

    async def get_employee(self, name_or_email: str) -> dict[str, Any] | None:
        data = await self._call("consultar_colaborador", {"nome_ou_email": name_or_email})
        return data if data.get("encontrado") else None
