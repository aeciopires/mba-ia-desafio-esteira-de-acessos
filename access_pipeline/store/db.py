"""SQLite persistence for requests (pedidos) and their audit trail.

Both live on disk under `var/`, so a request waiting for a human answer and
its trail survive an API restart. ADK session events are stored separately by
ADK's own SqliteSessionService.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    pedido_id      TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    texto          TEXT NOT NULL,
    situacao       TEXT NOT NULL,
    pendencia      TEXT,
    pedido         TEXT,
    criados        TEXT NOT NULL DEFAULT '[]',
    revogados      TEXT NOT NULL DEFAULT '[]',
    erro           TEXT,
    invocation_id  TEXT,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id  TEXT NOT NULL,
    horario    TEXT NOT NULL,
    etapa      TEXT NOT NULL,
    detalhe    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_pedido ON audit_events(pedido_id, id);
"""

_JSON_FIELDS = ("pendencia", "pedido", "criados", "revogados", "erro")


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class PipelineStore:
    def __init__(self, path: Path):
        self.path = path

    async def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.path) as db:
            await db.executescript(SCHEMA)
            await db.commit()

    def _connect(self) -> aiosqlite.Connection:
        return aiosqlite.connect(self.path, timeout=30)

    # --- requests ---------------------------------------------------------------

    async def create_request(self, pedido_id: str, session_id: str, texto: str) -> None:
        ts = now_iso()
        async with self._connect() as db:
            await db.execute(
                "INSERT INTO requests (pedido_id, session_id, texto, situacao, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (pedido_id, session_id, texto, "em_andamento", ts, ts),
            )
            await db.commit()

    async def update_request(self, pedido_id: str, **fields: Any) -> None:
        if not fields:
            return
        columns, values = [], []
        for key, value in fields.items():
            columns.append(f"{key} = ?")
            values.append(json.dumps(value, ensure_ascii=False) if key in _JSON_FIELDS and value is not None else value)
        columns.append("updated_at = ?")
        values.extend([now_iso(), pedido_id])
        async with self._connect() as db:
            await db.execute(f"UPDATE requests SET {', '.join(columns)} WHERE pedido_id = ?", values)  # noqa: S608 - keys are internal
            await db.commit()

    async def get_request(self, pedido_id: str) -> dict[str, Any] | None:
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM requests WHERE pedido_id = ?", (pedido_id,)) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        data = dict(row)
        for key in _JSON_FIELDS:
            if data.get(key) is not None:
                data[key] = json.loads(data[key])
        return data

    async def claim_pending(self, pedido_id: str, pendencia_id: str) -> dict[str, Any] | None:
        """Atomically take the open pending item if its id matches; returns it, or None (-> 409)."""
        async with self._connect() as db:
            await db.execute("BEGIN IMMEDIATE")
            async with db.execute("SELECT pendencia FROM requests WHERE pedido_id = ?", (pedido_id,)) as cursor:
                row = await cursor.fetchone()
            pending = json.loads(row[0]) if row and row[0] else None
            if not pending or pending.get("id") != pendencia_id:
                await db.execute("ROLLBACK")
                return None
            await db.execute(
                "UPDATE requests SET pendencia = NULL, situacao = 'em_andamento', updated_at = ? WHERE pedido_id = ?",
                (now_iso(), pedido_id),
            )
            await db.commit()
        return pending

    async def restore_pending(self, pedido_id: str, pending: dict[str, Any]) -> None:
        """Put a pending item back when resuming failed before the workflow accepted the answer."""
        await self.update_request(pedido_id, pendencia=pending, situacao="aguardando_resposta")

    async def count_pending(self) -> dict[str, int]:
        query = "SELECT pendencia FROM requests WHERE situacao = 'aguardando_resposta'"
        async with self._connect() as db, db.execute(query) as cursor:
            rows = await cursor.fetchall()
        counts: dict[str, int] = {}
        for (raw,) in rows:
            tipo = json.loads(raw).get("tipo", "desconhecido") if raw else "desconhecido"
            counts[tipo] = counts.get(tipo, 0) + 1
        return counts

    # --- audit trail ------------------------------------------------------------

    async def add_event(self, pedido_id: str, etapa: str, detalhe: Any) -> None:
        async with self._connect() as db:
            await db.execute(
                "INSERT INTO audit_events (pedido_id, horario, etapa, detalhe) VALUES (?, ?, ?, ?)",
                (pedido_id, now_iso(), etapa, json.dumps(detalhe, ensure_ascii=False, default=str)),
            )
            await db.commit()

    async def list_events(self, pedido_id: str) -> list[dict[str, Any]]:
        async with (
            self._connect() as db,
            db.execute("SELECT horario, etapa, detalhe FROM audit_events WHERE pedido_id = ? ORDER BY id", (pedido_id,)) as cursor,
        ):
            rows = await cursor.fetchall()
        return [{"horario": h, "etapa": e, "detalhe": json.loads(d)} for h, e, d in rows]
