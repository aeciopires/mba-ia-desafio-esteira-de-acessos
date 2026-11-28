"""Guarantee 1: the policy is computed in code from dados/politica.json."""

import pytest

from access_pipeline.errors import PolicyError
from access_pipeline.policy.engine import Access, AccessPlan, compute_access_plan, revocation_scope


def labels(accesses):
    return sorted(a.label() for a in accesses)


def test_carla_risco_pleno(policy):
    plan = compute_access_plan(policy, email="carla.mendes@nimbus.dev", team="risco", level="pleno")
    assert labels(plan.regular) == sorted(
        [
            "email:carla.mendes@nimbus.dev",
            "github:risco",
            "chat:geral",
            "chat:avisos",
            "chat:risco",
            "nuvem:leitura-basica",
            "nuvem:risco-leitura",
            "nuvem:deploy-homolog",
        ]
    )
    assert plan.sensitive == []


def test_plataforma_senior_has_sensitive_split(policy):
    plan = compute_access_plan(policy, email="beatriz.nunes@nimbus.dev", team="plataforma", level="senior")
    assert labels(plan.sensitive) == ["github:infraestrutura", "nuvem:deploy-producao"]
    assert "github:plataforma" in labels(plan.regular)
    assert "nuvem:deploy-homolog" in labels(plan.regular)


def test_junior_gets_only_base_and_team(policy):
    plan = compute_access_plan(policy, email="renata.duarte@nimbus.dev", team="pagamentos", level="junior")
    assert plan.by_system("nuvem") == ["leitura-basica", "pagamentos-leitura"]
    assert plan.by_system("chat") == ["geral", "avisos", "pagamentos"]


def test_no_duplicates_when_layers_repeat(policy):
    policy = {**policy, "por_nivel": {**policy["por_nivel"], "pleno": {"papeis_nuvem": ["leitura-basica", "deploy-homolog"]}}}
    plan = compute_access_plan(policy, email="a.b@nimbus.dev", team="risco", level="pleno")
    assert plan.by_system("nuvem").count("leitura-basica") == 1


def test_unknown_team_or_level_raises(policy):
    with pytest.raises(PolicyError):
        compute_access_plan(policy, email="a.b@nimbus.dev", team="juridico", level="pleno")
    with pytest.raises(PolicyError):
        compute_access_plan(policy, email="a.b@nimbus.dev", team="risco", level="estagiario")


def test_revocation_scope_covers_every_team_channel_and_role(policy):
    scope = revocation_scope(policy)
    assert "infraestrutura" in scope["github"] and "pagamentos" in scope["github"]
    assert {"geral", "avisos", "dados", "risco", "plataforma", "pagamentos"} <= set(scope["chat"])
    assert "deploy-producao" in scope["nuvem"]


def test_plan_roundtrip(policy):
    plan = compute_access_plan(policy, email="t.p@nimbus.dev", team="plataforma", level="senior")
    again = AccessPlan.from_dict(plan.to_dict())
    assert again.regular == plan.regular and again.sensitive == plan.sensitive
    assert Access("github", "x").label() == "github:x"
