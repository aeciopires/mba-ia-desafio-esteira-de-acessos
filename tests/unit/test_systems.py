"""Guarantee 3 (idempotency) and Guarantee 5 (offboarding) against the fake systems."""

import pytest

from access_pipeline.errors import RetriesExhaustedError, UnexpectedSystemResponseError
from access_pipeline.systems.http import RetryPolicy
from access_pipeline.systems.provisioning import provision, revoke

EMAIL = "nova.pessoa@nimbus.dev"


async def test_email_504_then_409_counts_as_created(clients, fake_systems, retry):
    fake_systems.fail("email", "grava_e_falha")
    result = await provision(clients, "email", [EMAIL], email=EMAIL, request_id="p1", policy=retry)
    assert result[0]["resultado"] == "criado"
    assert fake_systems.effects() == ["criado", "ja_existia"]


async def test_chat_unavailable_three_times_creates_once(clients, fake_systems, retry):
    fake_systems.fail("chat", "indisponivel", 3)
    await provision(clients, "chat", ["geral"], email=EMAIL, request_id="p1", policy=retry)
    assert fake_systems.state(EMAIL)["chat"] == {"geral": 1}
    assert "duplicado" not in fake_systems.effects()


async def test_chat_write_then_fail_replays_with_same_key(clients, fake_systems, retry):
    fake_systems.fail("chat", "grava_e_falha")
    await provision(clients, "chat", ["geral"], email=EMAIL, request_id="p1", policy=retry)
    assert fake_systems.state(EMAIL)["chat"] == {"geral": 1}
    assert fake_systems.effects() == ["criado", "ja_existia"]


async def test_cloud_write_then_fail_rereads_instead_of_reposting(clients, fake_systems, retry):
    fake_systems.fail("nuvem", "grava_e_falha")
    result = await provision(clients, "nuvem", ["leitura-basica", "risco-leitura"], email=EMAIL, request_id="p1", policy=retry)
    assert [r["resultado"] for r in result] == ["criado", "criado"]
    assert fake_systems.state(EMAIL)["nuvem"] == {"leitura-basica": 1, "risco-leitura": 1}
    assert "duplicado" not in fake_systems.effects()


async def test_provision_twice_is_a_noop(clients, fake_systems, retry):
    for _ in range(2):
        for system, resources in (("email", [EMAIL]), ("github", ["risco"]), ("chat", ["geral"]), ("nuvem", ["leitura-basica"])):
            await provision(clients, system, resources, email=EMAIL, request_id="p1", policy=retry)
    assert "duplicado" not in fake_systems.effects()
    assert fake_systems.state(EMAIL) == {"email": True, "github": ["risco"], "chat": {"geral": 1}, "nuvem": {"leitura-basica": 1}}


async def test_retries_exhausted_raises_with_hint(clients, fake_systems):
    fake_systems.fail("github", "indisponivel", 10)
    with pytest.raises(RetriesExhaustedError) as error:
        await provision(clients, "github", ["risco"], email=EMAIL, request_id="p1", policy=RetryPolicy(3, 0, 0))
    assert error.value.code == "E-SYSTEM-RETRIES-EXHAUSTED" and error.value.hint


async def test_cloud_retries_exhausted(clients, fake_systems):
    fake_systems.fail("nuvem", "indisponivel", 10)
    with pytest.raises(RetriesExhaustedError):
        await provision(clients, "nuvem", ["leitura-basica"], email=EMAIL, request_id="p1", policy=RetryPolicy(3, 0, 0))


async def test_unexpected_status_is_not_retried(clients, fake_systems, retry):
    with pytest.raises(UnexpectedSystemResponseError):
        await clients.transport.write(
            system="email", operation="x", target="x", method="POST", path="/rota/inexistente", ok=(201,), policy=retry
        )


async def test_revoke_removes_everything_of_one_person_only(clients, fake_systems, policy, retry):
    from access_pipeline.policy.engine import revocation_scope

    priscila_before = fake_systems.state("priscila.alencar@nimbus.dev")
    fake_systems.fail("nuvem", "grava_e_falha")
    fake_systems.fail("email", "indisponivel", 2)
    for system in ("email", "github", "chat", "nuvem"):
        await revoke(clients, system, email="marcos.vieira@nimbus.dev", scope=revocation_scope(policy), policy=retry)
    assert fake_systems.state("marcos.vieira@nimbus.dev") == {"email": False, "github": [], "chat": {}, "nuvem": {}}
    assert fake_systems.state("priscila.alencar@nimbus.dev") == priscila_before


async def test_revoke_nothing_to_do(clients, fake_systems, policy, retry):
    from access_pipeline.policy.engine import revocation_scope

    for system in ("email", "github", "chat", "nuvem"):
        assert await revoke(clients, system, email=EMAIL, scope=revocation_scope(policy), policy=retry) == []


async def test_github_and_chat_report_created_after_write_then_fail(clients, fake_systems, retry):
    fake_systems.fail("github", "grava_e_falha")
    fake_systems.fail("chat", "grava_e_falha")
    github = await provision(clients, "github", ["risco"], email=EMAIL, request_id="p1", policy=retry)
    chat = await provision(clients, "chat", ["risco"], email=EMAIL, request_id="p1", policy=retry)
    assert github[0]["resultado"] == "criado" and chat[0]["resultado"] == "criado"


async def test_existing_access_is_reported_as_existing(clients, fake_systems, retry):
    marcos = "marcos.vieira@nimbus.dev"
    assert (await provision(clients, "email", [marcos], email=marcos, request_id="p", policy=retry))[0]["resultado"] == "ja_existia"
    assert (await provision(clients, "github", ["pagamentos"], email=marcos, request_id="p", policy=retry))[0]["resultado"] == "ja_existia"
    assert (await provision(clients, "chat", ["geral"], email=marcos, request_id="p", policy=retry))[0]["resultado"] == "ja_existia"
    assert (await provision(clients, "nuvem", ["leitura-basica"], email=marcos, request_id="p", policy=retry))[0][
        "resultado"
    ] == "ja_existia"
