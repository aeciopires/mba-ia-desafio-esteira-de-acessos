"""Deterministic, rule-based stand-in for Gemini (EXTRACTOR_MODEL=offline-rules).

Only for automated tests and local runs without a Google AI Studio key. It
implements the same contract as the real model (an LlmAgent with
`output_schema`), so the workflow, the API and the guarantees are exercised end
to end; it is never the default.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

_PAIR = re.compile(r"([a-z0-9-]+) \(([^)]+)\)")
_NAME = r"[A-ZÀ-Ý][a-zà-ÿ]+"
_PERSON = re.compile(rf"\b(?:d[aoe]s?)\s+({_NAME}(?:\s+(?:d[aoe]s?\s+)?{_NAME})+)")
_TEAM = re.compile(r"\btime\s+(?:d[aoe]\s+)?([A-Za-zÀ-ÿ]+)", re.IGNORECASE)
_LEVELS = {"junior": "junior", "pleno": "pleno", "plena": "pleno", "senior": "senior"}


def _norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _catalog(instruction: str) -> tuple[dict[str, str], dict[str, str]]:
    teams: dict[str, str] = {}
    roles: dict[str, str] = {}
    for line in instruction.splitlines():
        if line.startswith("Teams:"):
            teams = {_norm(name): tid for tid, name in _PAIR.findall(line)} | {tid: tid for tid, _ in _PAIR.findall(line)}
        elif line.startswith("Roles:"):
            roles = {_norm(name): rid for rid, name in _PAIR.findall(line)}
    return teams, roles


def _apply(segment: str, result: dict, teams: dict[str, str], roles: dict[str, str]) -> None:
    norm = _norm(segment)
    if re.search(r"\b(admiss|contrata)", norm):
        result["tipo"] = "admissao"
    if re.search(r"\b(deslig|demiss|ultimo dia)", norm):
        result["tipo"] = "desligamento"
    person = _PERSON.search(segment)
    if person and result.get("pessoa") is None:
        result["pessoa"] = person.group(1)
    team = _TEAM.search(segment)
    if team:
        mention = team.group(1)
        result["time"] = teams.get(_norm(mention), mention)
    gendered = re.sub(r"\bengenheira\b", "engenheiro", norm)
    for name, rid in roles.items():
        if name in gendered:
            result["cargo"] = rid
    for word in re.findall(r"[a-z]+", norm):
        if word in _LEVELS:
            result["nivel"] = _LEVELS[word]


class OfflineRulesLlm(BaseLlm):
    model: str = "offline-rules"

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
        instruction = str(llm_request.config.system_instruction or "") if llm_request.config else ""
        teams, roles = _catalog(instruction)
        text = "\n".join(p.text or "" for c in llm_request.contents for p in (c.parts or []) if p.text)
        result: dict = {"tipo": None, "pessoa": None, "time": None, "cargo": None, "nivel": None}
        for line in text.splitlines():
            if line.startswith("Pedido do RH:") or "Resposta do RH:" in line:
                _apply(line.split(":", 1)[1], result, teams, roles)
        if result["tipo"] == "desligamento":
            result.update(time=None, cargo=None, nivel=None)
        usage = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=len(text) // 4, candidates_token_count=20, total_token_count=len(text) // 4 + 20
        )
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=json.dumps(result, ensure_ascii=False))]), usage_metadata=usage
        )
