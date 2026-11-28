"""In-memory fakes of the Nimbus systems (HTTP) and directory (MCP) for unit tests.

They mirror the documented behavior of the real simulators, including the
failure modes `indisponivel` and `grava_e_falha`, without importing `nimbus`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from typing import Any
from urllib.parse import unquote

import httpx

TEAMS = [
    {"id": "pagamentos", "nome": "Pagamentos", "gestor": {"id": "g1", "nome": "Helena Braga", "email": "helena.braga@nimbus.dev"}},
    {"id": "risco", "nome": "Risco", "gestor": {"id": "g2", "nome": "Otávio Lins", "email": "otavio.lins@nimbus.dev"}},
    {"id": "plataforma", "nome": "Plataforma", "gestor": {"id": "g3", "nome": "Sofia Arantes", "email": "sofia.arantes@nimbus.dev"}},
    {"id": "dados", "nome": "Dados", "gestor": {"id": "g4", "nome": "Caio Ferraz", "email": "caio.ferraz@nimbus.dev"}},
]
ROLES = [
    {"id": "engenheiro-de-software", "nome": "Engenheiro de software"},
    {"id": "engenheiro-de-dados", "nome": "Engenheiro de dados"},
    {"id": "analista-de-produto", "nome": "Analista de produto"},
]
LEVELS = ["junior", "pleno", "senior"]
EMPLOYEES = [
    {
        "id": "c1",
        "nome": "Marcos Vieira",
        "email": "marcos.vieira@nimbus.dev",
        "time": "pagamentos",
        "cargo": "engenheiro-de-software",
        "nivel": "senior",
        "situacao": "ativo",
    },
    {
        "id": "c2",
        "nome": "Priscila Alencar",
        "email": "priscila.alencar@nimbus.dev",
        "time": "dados",
        "cargo": "engenheiro-de-dados",
        "nivel": "pleno",
        "situacao": "ativo",
    },
]


def _norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.strip().casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class FakeDirectory:
    """Same interface as access_pipeline.directory.mcp_client.DirectoryClient."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.observers: list = []

    async def list_teams(self):
        self.calls.append(("listar_times", None))
        return TEAMS

    async def get_team(self, name_or_id: str):
        self.calls.append(("consultar_time", name_or_id))
        wanted = _norm(name_or_id)
        return next(({"encontrado": True, **t} for t in TEAMS if wanted in (_norm(t["id"]), _norm(t["nome"]))), None)

    async def list_roles(self):
        self.calls.append(("listar_cargos", None))
        return ROLES, LEVELS

    async def get_employee(self, name_or_email: str):
        self.calls.append(("consultar_colaborador", name_or_email))
        wanted = _norm(name_or_email)
        return next(({"encontrado": True, **e} for e in EMPLOYEES if wanted in (_norm(e["email"]), _norm(e["nome"]))), None)


class FakeSystems:
    """httpx transport that behaves like the four simulated systems."""

    def __init__(self) -> None:
        self.emails: set[str] = {"marcos.vieira@nimbus.dev", "priscila.alencar@nimbus.dev"}
        self.github: dict[str, set[str]] = defaultdict(
            set, {"pagamentos": {"marcos.vieira@nimbus.dev"}, "dados": {"priscila.alencar@nimbus.dev"}}
        )
        self.chat: dict[str, list[dict]] = defaultdict(list)
        self.chat_keys: dict[tuple[str, str], dict] = {}
        self.cloud: list[dict] = []
        self.failures: dict[str, list[str]] = defaultdict(list)
        self.log: list[dict] = []
        self._seq = 0
        for channel in ("geral", "avisos", "pagamentos"):
            self._chat_add(channel, "marcos.vieira@nimbus.dev")
        for channel in ("geral", "avisos", "dados"):
            self._chat_add(channel, "priscila.alencar@nimbus.dev")
        for role in ("leitura-basica", "pagamentos-leitura", "deploy-homolog", "deploy-producao"):
            self._cloud_add("marcos.vieira@nimbus.dev", role)
        for role in ("leitura-basica", "dados-leitura", "deploy-homolog"):
            self._cloud_add("priscila.alencar@nimbus.dev", role)

    # --- helpers ---
    def _id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq}"

    def _chat_add(self, channel: str, email: str) -> dict:
        record = {"id": self._id("reg"), "canal": channel, "email": email}
        self.chat[channel].append(record)
        return record

    def _cloud_add(self, email: str, role: str) -> dict:
        record = {"id": self._id("atr"), "email": email, "papel": role}
        self.cloud.append(record)
        return record

    def fail(self, system: str, mode: str, times: int = 1) -> None:
        self.failures[system].extend([mode] * times)

    def effects(self) -> list[str]:
        return [c["efeito"] for c in self.log]

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    # --- dispatcher ---
    def handle(self, request: httpx.Request) -> httpx.Response:
        path = unquote(request.url.path)
        method = request.method
        body = json.loads(request.content) if request.content else None
        system = path.strip("/").split("/")[0]
        if method == "GET":
            return self._read(path, request)
        mode = self.failures[system].pop(0) if self.failures[system] else "nenhum"
        if mode == "indisponivel":
            self.log.append({"sistema": system, "metodo": method, "caminho": path, "status": 503, "efeito": "nenhum"})
            return httpx.Response(503, json={"erro": "sistema indisponível"})
        status, effect, content = self._write(method, path, body, request)
        if mode == "grava_e_falha":
            status, content = 504, {"erro": "tempo de resposta esgotado"}
        self.log.append({"sistema": system, "metodo": method, "caminho": path, "status": status, "efeito": effect})
        return httpx.Response(status) if status == 204 else httpx.Response(status, json=content)

    def _read(self, path: str, request: httpx.Request) -> httpx.Response:
        if path == "/email/contas":
            return httpx.Response(200, json={"contas": sorted(self.emails)})
        if m := re.fullmatch(r"/github/times/([^/]+)/membros", path):
            return httpx.Response(200, json={"time": m[1], "membros": sorted(self.github[m[1]])})
        if m := re.fullmatch(r"/chat/canais/([^/]+)/membros", path):
            return httpx.Response(200, json={"canal": m[1], "registros": list(self.chat[m[1]])})
        if path == "/nuvem/papeis":
            email = request.url.params.get("email")
            return httpx.Response(200, json={"atribuicoes": [dict(a) for a in self.cloud if email is None or a["email"] == email]})
        return httpx.Response(404, json={"erro": "rota desconhecida"})

    def _write(self, method: str, path: str, body: Any, request: httpx.Request) -> tuple[int, str, Any]:
        if method == "POST" and path == "/email/contas":
            if body["email"] in self.emails:
                return 409, "ja_existia", {"erro": "conta já existe"}
            self.emails.add(body["email"])
            return 201, "criado", body
        if method == "DELETE" and (m := re.fullmatch(r"/email/contas/(.+)", path)):
            if m[1] not in self.emails:
                return 404, "nao_encontrado", {"erro": "conta não encontrada"}
            self.emails.discard(m[1])
            return 204, "removido", None
        if m := re.fullmatch(r"/github/times/([^/]+)/membros/(.+)", path):
            team, email = m[1], m[2]
            if method == "PUT":
                existed = email in self.github[team]
                self.github[team].add(email)
                return 200, "ja_existia" if existed else "criado", {"time": team, "email": email, "ja_era_membro": existed}
            existed = email in self.github[team]
            self.github[team].discard(email)
            return 204, "removido" if existed else "nao_encontrado", None
        if method == "POST" and (m := re.fullmatch(r"/chat/canais/([^/]+)/membros", path)):
            channel, key = m[1], request.headers.get("Idempotency-Key")
            if key and (channel, key) in self.chat_keys:
                return 200, "ja_existia", self.chat_keys[(channel, key)]
            existed = any(r["email"] == body["email"] for r in self.chat[channel])
            record = self._chat_add(channel, body["email"])
            if key:
                self.chat_keys[(channel, key)] = record
            return 201, "duplicado" if existed else "criado", record
        if method == "DELETE" and (m := re.fullmatch(r"/chat/canais/([^/]+)/membros/(.+)", path)):
            channel, email = m[1], m[2]
            before = len(self.chat[channel])
            self.chat[channel] = [r for r in self.chat[channel] if r["email"] != email]
            return 204, "removido" if len(self.chat[channel]) < before else "nao_encontrado", None
        if method == "POST" and path == "/nuvem/papeis":
            existed = any(a["email"] == body["email"] and a["papel"] == body["papel"] for a in self.cloud)
            return 201, "duplicado" if existed else "criado", self._cloud_add(body["email"], body["papel"])
        if method == "DELETE" and (m := re.fullmatch(r"/nuvem/papeis/(.+)", path)):
            for a in self.cloud:
                if a["id"] == m[1]:
                    self.cloud.remove(a)
                    return 204, "removido", None
            return 404, "nao_encontrado", {"erro": "atribuição não encontrada"}
        return 404, "nenhum", {"erro": "rota desconhecida"}

    # --- assertions helpers ---
    def state(self, email: str) -> dict:
        return {
            "email": email in self.emails,
            "github": sorted(t for t, members in self.github.items() if email in members),
            "chat": {
                c: sum(1 for r in regs if r["email"] == email) for c, regs in self.chat.items() if any(r["email"] == email for r in regs)
            },
            "nuvem": {
                r: sum(1 for a in self.cloud if a["email"] == email and a["papel"] == r)
                for r in {a["papel"] for a in self.cloud if a["email"] == email}
            },
        }
