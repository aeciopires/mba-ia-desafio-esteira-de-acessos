"""Access policy applied in code (Guarantee 1).

The list of accesses a person receives is computed here, deterministically,
from `dados/politica.json` and the validated team and level. The language
model never sees, adds or removes anything from this list.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from access_pipeline.errors import PolicyError

SYSTEM_EMAIL = "email"
SYSTEM_GITHUB = "github"
SYSTEM_CHAT = "chat"
SYSTEM_CLOUD = "nuvem"
SYSTEMS = (SYSTEM_EMAIL, SYSTEM_GITHUB, SYSTEM_CHAT, SYSTEM_CLOUD)

# Policy block keys -> system name
_POLICY_KEYS = {"times_github": SYSTEM_GITHUB, "canais": SYSTEM_CHAT, "papeis_nuvem": SYSTEM_CLOUD}


@dataclass(frozen=True, order=True)
class Access:
    """One access: a system and a resource inside it."""

    system: str
    resource: str

    def label(self) -> str:
        return f"{self.system}:{self.resource}"


@dataclass
class AccessPlan:
    """What a person gets, split into regular and sensitive accesses."""

    email: str
    team: str
    level: str
    regular: list[Access] = field(default_factory=list)
    sensitive: list[Access] = field(default_factory=list)

    def by_system(self, system: str, *, sensitive: bool = False) -> list[str]:
        source = self.sensitive if sensitive else self.regular
        return [a.resource for a in source if a.system == system]

    def to_dict(self) -> dict[str, Any]:
        return {
            "email": self.email,
            "team": self.team,
            "level": self.level,
            "regular": [a.label() for a in self.regular],
            "sensitive": [a.label() for a in self.sensitive],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AccessPlan:
        return cls(
            email=data["email"],
            team=data["team"],
            level=data["level"],
            regular=[parse_access(label) for label in data.get("regular", [])],
            sensitive=[parse_access(label) for label in data.get("sensitive", [])],
        )


def parse_access(label: str) -> Access:
    system, _, resource = label.partition(":")
    return Access(system, resource)


def load_policy(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as handle:
            policy = json.load(handle)
    except FileNotFoundError as error:
        raise PolicyError(
            f"Arquivo de política não encontrado: {path}",
            hint="Rode a API a partir da raiz do repositório ou ajuste DATA_DIR no .env.",
        ) from error
    except json.JSONDecodeError as error:
        raise PolicyError(f"Política inválida em {path}: {error}", hint="Confira o JSON de dados/politica.json.") from error
    for key in ("todos", "por_time", "por_nivel"):
        if key not in policy:
            raise PolicyError(f"A política não tem o bloco obrigatório '{key}'.", hint="Confira dados/politica.json.")
    return policy


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def compute_access_plan(policy: dict[str, Any], *, email: str, team: str, level: str) -> AccessPlan:
    """Sum `todos` + `por_time[team]` + `por_nivel[level]` and split out the sensitive ones."""
    if team not in policy["por_time"]:
        raise PolicyError(f"O time '{team}' não existe na política.", hint="Times válidos: " + ", ".join(policy["por_time"]))
    if level not in policy["por_nivel"]:
        raise PolicyError(f"O nível '{level}' não existe na política.", hint="Níveis válidos: " + ", ".join(policy["por_nivel"]))

    layers = (policy["todos"], policy["por_time"][team], policy["por_nivel"][level])
    sensitive_cfg = policy.get("sensiveis", {})
    sensitive_set = {Access(system, r) for key, system in _POLICY_KEYS.items() for r in sensitive_cfg.get(key, [])}

    accesses: list[Access] = []
    if any(layer.get("email", False) for layer in layers):
        accesses.append(Access(SYSTEM_EMAIL, email))
    for key, system in _POLICY_KEYS.items():
        for resource in _unique([r for layer in layers for r in layer.get(key, [])]):
            accesses.append(Access(system, resource))

    plan = AccessPlan(email=email, team=team, level=level)
    for access in accesses:
        (plan.sensitive if access in sensitive_set else plan.regular).append(access)
    return plan


def revocation_scope(policy: dict[str, Any]) -> dict[str, list[str]]:
    """Every GitHub team, chat channel and cloud role that appears anywhere in the policy."""
    blocks: list[dict[str, Any]] = [policy["todos"], *policy["por_time"].values(), *policy["por_nivel"].values()]
    blocks.append(policy.get("sensiveis", {}))
    scope: dict[str, list[str]] = {}
    for key, system in _POLICY_KEYS.items():
        scope[system] = sorted({r for block in blocks for r in block.get(key, [])})
    return scope
