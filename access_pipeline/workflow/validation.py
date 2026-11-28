"""Checks the extracted request against the company directory (via MCP), in code.

The model may return a value that does not exist (for example "Jurídico"). This
module never guesses: anything missing or unknown becomes a question to HR.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from access_pipeline.directory.mcp_client import DirectoryClient
from access_pipeline.policy.email import build_email

_LEVEL_ALIASES = {"plena": "pleno", "jr": "junior", "sr": "senior"}


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.strip().casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


@dataclass
class ValidationResult:
    request: dict[str, Any] | None = None
    question: str | None = None
    problems: list[str] = field(default_factory=list)


def _match_role(value: str, roles: list[dict[str, Any]]) -> str | None:
    wanted = normalize(value)
    wanted_gender = re.sub(r"\bengenheira\b", "engenheiro", wanted).replace(" ", "-")
    for role in roles:
        candidates = {normalize(role["id"]), normalize(role["nome"]), normalize(role["nome"]).replace(" ", "-")}
        if wanted in candidates or wanted_gender in candidates:
            return role["id"]
    return None


def _match_level(value: str, levels: list[str]) -> str | None:
    wanted = normalize(value)
    wanted = _LEVEL_ALIASES.get(wanted, wanted)
    return wanted if wanted in levels else None


async def validate_extracted(extracted: dict[str, Any], directory: DirectoryClient) -> ValidationResult:
    tipo = extracted.get("tipo")
    person = (extracted.get("pessoa") or "").strip()

    if tipo not in ("admissao", "desligamento"):
        name = f" de {person}" if person else ""
        return ValidationResult(question=f"O pedido{name} é uma admissão ou um desligamento?", problems=["tipo_ausente"])
    if not person:
        verb = "admitida" if tipo == "admissao" else "desligada"
        return ValidationResult(question=f"Qual é o nome completo da pessoa a ser {verb}?", problems=["pessoa_ausente"])

    if tipo == "desligamento":
        employee = await directory.get_employee(person)
        if employee is None:
            return ValidationResult(
                question=(
                    f"Não encontrei '{person}' entre os colaboradores do diretório. "
                    "Qual é o nome completo ou o e-mail de quem será desligado?"
                ),
                problems=["pessoa_inexistente"],
            )
        if employee.get("situacao") != "ativo":
            return ValidationResult(
                question=f"{employee['nome']} não está ativo no diretório (situação: {employee.get('situacao')}). Quem deve ser desligado?",
                problems=["pessoa_inativa"],
            )
        return ValidationResult(
            request={
                "tipo": "desligamento",
                "pessoa": employee["nome"],
                "email": employee["email"],
                "time": employee.get("time"),
                "cargo": employee.get("cargo"),
                "nivel": employee.get("nivel"),
            }
        )

    # Admission
    if len(person.split()) < 2:
        return ValidationResult(question=f"Qual é o nome completo (nome e sobrenome) de {person}?", problems=["pessoa_incompleta"])
    problems: list[str] = []
    questions: list[str] = []

    team_value = extracted.get("time")
    team: dict[str, Any] | None = None
    teams = await directory.list_teams()
    team_names = ", ".join(t["nome"] for t in teams)
    if not team_value:
        problems.append("time_ausente")
        questions.append(f"Qual é o time de {person}? Times existentes: {team_names}.")
    else:
        team = await directory.get_team(team_value)
        if team is None:
            problems.append("time_inexistente")
            questions.append(f"O time '{team_value}' não existe no diretório. Qual é o time de {person}? Times existentes: {team_names}.")

    roles, levels = await directory.list_roles()
    role_value = extracted.get("cargo")
    role_id = _match_role(role_value, roles) if role_value else None
    if not role_value:
        problems.append("cargo_ausente")
        questions.append(f"Qual é o cargo de {person}? Cargos existentes: {', '.join(r['nome'] for r in roles)}.")
    elif role_id is None:
        problems.append("cargo_inexistente")
        questions.append(
            f"O cargo '{role_value}' não existe no diretório. Qual é o cargo de {person}? "
            f"Cargos existentes: {', '.join(r['nome'] for r in roles)}."
        )

    level_value = extracted.get("nivel")
    level = _match_level(level_value, levels) if level_value else None
    if not level_value:
        problems.append("nivel_ausente")
        questions.append(f"Qual é o nível de {person}? Níveis existentes: {', '.join(levels)}.")
    elif level is None:
        problems.append("nivel_inexistente")
        questions.append(f"O nível '{level_value}' não existe. Qual é o nível de {person}? Níveis existentes: {', '.join(levels)}.")

    if problems:
        return ValidationResult(question=" ".join(questions), problems=problems)

    assert team is not None and role_id is not None and level is not None
    return ValidationResult(
        request={
            "tipo": "admissao",
            "pessoa": person,
            "email": build_email(person),
            "time": team["id"],
            "cargo": role_id,
            "nivel": level,
            "gestor": team.get("gestor"),
        }
    )
