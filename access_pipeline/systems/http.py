"""HTTP transport to the Nimbus systems with retries and per-attempt observation.

Retries are only safe because every operation built on top of this module is
idempotent by construction (see the per-system modules). This layer only decides
*when* to try again: 5xx/429, timeouts and connection errors are retried with
exponential backoff and jitter; any other unexpected status stops immediately.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

import httpx

from access_pipeline.errors import RetriesExhaustedError, SystemUnavailableError, UnexpectedSystemResponseError

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


@dataclass
class CallRecord:
    """One HTTP attempt against a Nimbus system, as recorded in the audit trail."""

    system: str
    operation: str
    target: str
    method: str
    path: str
    attempt: int
    status: int | None
    outcome: str
    duration_s: float
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = {
            "sistema": self.system,
            "operacao": self.operation,
            "alvo": self.target,
            "metodo": self.method,
            "caminho": self.path,
            "tentativa": self.attempt,
            "status_http": self.status,
            "resultado": self.outcome,
            "duracao_ms": round(self.duration_s * 1000),
        }
        if self.error:
            data["erro"] = self.error
        if self.extra:
            data.update(self.extra)
        return data


CallObserver = Callable[[CallRecord], Awaitable[None] | None]


@dataclass
class RetryPolicy:
    max_attempts: int = 8
    base_delay_s: float = 0.3
    max_delay_s: float = 5.0

    def delay(self, attempt: int) -> float:
        backoff = min(self.max_delay_s, self.base_delay_s * (2 ** (attempt - 1)))
        return backoff * (0.5 + random.random() / 2)  # noqa: S311 - jitter, not crypto


class SystemsTransport:
    """Shared async HTTP client for the four Nimbus systems."""

    def __init__(self, base_url: str, *, timeout_s: float = 10.0, client: httpx.AsyncClient | None = None):
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(base_url=self.base_url, timeout=timeout_s)
        self.observers: list[CallObserver] = []

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _notify(self, record: CallRecord) -> None:
        for observer in self.observers:
            try:
                result = observer(record)
                if asyncio.iscoroutine(result):
                    await result
            except Exception:  # pragma: no cover - observers must never break provisioning
                logger.exception("call observer failed")

    async def read(self, system: str, operation: str, target: str, path: str, *, params: dict[str, Any] | None = None) -> Any:
        """GET with retries on transport errors. Reads are not affected by the failure modes."""
        last_error: str | None = None
        for attempt in range(1, 6):
            try:
                response = await self._client.get(path, params=params)
            except httpx.HTTPError as error:
                last_error = repr(error)
                logger.warning("read %s %s failed (attempt %d): %s", system, path, attempt, last_error)
                await asyncio.sleep(0.2 * attempt)
                continue
            if response.status_code == 200:
                return response.json()
            last_error = f"HTTP {response.status_code}: {response.text[:200]}"
            if response.status_code not in RETRYABLE_STATUS:
                break
            await asyncio.sleep(0.2 * attempt)
        raise SystemUnavailableError(
            f"Leitura em {system} ({path}) falhou: {last_error}",
            hint=f"Confira se `uv run nimbus-sistemas` está no ar em {self.base_url}.",
        )

    async def write(
        self,
        *,
        system: str,
        operation: str,
        target: str,
        method: str,
        path: str,
        ok: Iterable[int],
        policy: RetryPolicy,
        json: Any = None,
        headers: dict[str, str] | None = None,
        attempt_offset: int = 0,
        single_attempt: bool = False,
    ) -> httpx.Response | None:
        """Send one write, retrying while the failure is transient.

        Returns the response when its status is in `ok`. With `single_attempt`,
        returns None on a transient failure so the caller can re-check state
        before trying again (used by the cloud system, which has no idempotency key).
        """
        ok_set = set(ok)
        attempts = 1 if single_attempt else policy.max_attempts
        last: str = ""
        for index in range(1, attempts + 1):
            attempt = attempt_offset + index
            started = time.perf_counter()
            status: int | None = None
            error: str | None = None
            try:
                response = await self._client.request(method, path, json=json, headers=headers)
                status = response.status_code
            except httpx.TimeoutException as exc:
                error = f"timeout: {exc!r}"
            except httpx.TransportError as exc:
                error = f"conexão: {exc!r}"
            duration = time.perf_counter() - started

            if status is not None and status in ok_set:
                await self._notify(CallRecord(system, operation, target, method, path, attempt, status, "ok", duration))
                # Lets callers tell "already existed" from "created by an earlier attempt of ours".
                response.extensions["nimbus_attempts"] = index
                return response
            if status is not None and status not in RETRYABLE_STATUS:
                await self._notify(
                    CallRecord(system, operation, target, method, path, attempt, status, "erro_inesperado", duration, response.text[:300])
                )
                raise UnexpectedSystemResponseError(
                    f"{system} respondeu {status} inesperado em {method} {path}.",
                    hint="Confira a versão dos sistemas da Nimbus e o corpo enviado.",
                    details={"resposta": response.text[:300]},
                )

            last = error or f"HTTP {status}"
            await self._notify(CallRecord(system, operation, target, method, path, attempt, status, "falha_transitoria", duration, error))
            if single_attempt:
                return None
            if index < attempts:
                await asyncio.sleep(policy.delay(index))

        raise RetriesExhaustedError(
            f"{system} não concluiu {operation} em {target} após {attempts} tentativas (última falha: {last}).",
            hint="O sistema continua indisponível. Confira GET /admin/falhas nos sistemas da Nimbus ou aumente RETRY_MAX_ATTEMPTS.",
            details={"sistema": system, "operacao": operation, "alvo": target},
        )
