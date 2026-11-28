"""API contract and workflow, end to end in-process: offline model + fake systems + fake directory."""

from __future__ import annotations

import httpx
import pytest
from fakes import FakeDirectory, FakeSystems
from fastapi.testclient import TestClient

import access_pipeline.api.app as app_module
from access_pipeline.config import Settings
from access_pipeline.runtime import build_runtime
from access_pipeline.systems.http import SystemsTransport
from access_pipeline.systems.provisioning import SystemClients


@pytest.fixture
def world(tmp_path, monkeypatch):
    systems, directory = FakeSystems(), FakeDirectory()

    def patched_build_runtime(settings):
        runtime = build_runtime(settings)
        observers = runtime.clients.transport.observers
        transport = SystemsTransport(
            "http://nimbus.test", client=httpx.AsyncClient(base_url="http://nimbus.test", transport=systems.transport())
        )
        transport.observers.extend(observers)
        runtime.clients = SystemClients.build(transport)
        runtime.directory = directory
        return runtime

    monkeypatch.setattr(app_module, "build_runtime", patched_build_runtime)
    settings = Settings(EXTRACTOR_MODEL="offline-rules", VAR_DIR=tmp_path, RETRY_BASE_DELAY_S=0, RETRY_MAX_DELAY_S=0)
    return systems, directory, settings


def client_for(settings) -> TestClient:
    return TestClient(app_module.create_app(settings))


def open_request(client, text):
    response = client.post("/pedidos", json={"texto": text})
    assert response.status_code == 201, response.text
    body = response.json()
    assert list(body)[:5] == ["pedido_id", "situacao", "pendencia", "pedido", "acessos"]
    return body


def test_complete_admission(world):
    systems, _, settings = world
    with client_for(settings) as client:
        body = open_request(client, "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03.")
        assert body["situacao"] == "concluido" and body["pendencia"] is None
        assert body["pedido"] == {
            "tipo": "admissao",
            "pessoa": "Carla Mendes",
            "time": "risco",
            "cargo": "engenheiro-de-software",
            "nivel": "pleno",
            "email": "carla.mendes@nimbus.dev",
        }
        assert "github:risco" in body["acessos"]["criados"]
        assert client.get(f"/pedidos/{body['pedido_id']}").json() == body
    assert systems.state("carla.mendes@nimbus.dev")["nuvem"] == {"leitura-basica": 1, "risco-leitura": 1, "deploy-homolog": 1}


def test_missing_then_unknown_team_then_done(world):
    systems, _, settings = world
    with client_for(settings) as client:
        body = open_request(client, "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.")
        assert body["situacao"] == "aguardando_resposta" and body["pendencia"]["tipo"] == "dado_faltante"
        pid, first = body["pedido_id"], body["pendencia"]["id"]
        again = client.post(f"/pedidos/{pid}/respostas", json={"pendencia_id": first, "resposta": {"texto": "É do time Jurídico"}}).json()
        assert again["situacao"] == "aguardando_resposta" and again["pendencia"]["id"] != first
        assert systems.state("rodrigo.salles@nimbus.dev") == {"email": False, "github": [], "chat": {}, "nuvem": {}}
        assert client.post(f"/pedidos/{pid}/respostas", json={"pendencia_id": first, "resposta": {"texto": "Dados"}}).status_code == 409
        bad = client.post(f"/pedidos/{pid}/respostas", json={"pendencia_id": again["pendencia"]["id"], "resposta": {"aprovado": True}})
        assert bad.status_code == 422
        done = client.post(
            f"/pedidos/{pid}/respostas", json={"pendencia_id": again["pendencia"]["id"], "resposta": {"texto": "É do time de Dados"}}
        ).json()
        assert done["situacao"] == "concluido"
        assert done["pedido"]["time"] == "dados"


def test_approval_survives_restart_and_409_on_repeat(world):
    systems, _, settings = world
    with client_for(settings) as client:
        body = open_request(client, "Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma.")
        assert body["pendencia"]["tipo"] == "aprovacao"
        assert body["pendencia"]["gestor"]["nome"] == "Sofia Arantes"
        assert sorted(body["pendencia"]["acessos_sensiveis"]) == ["github:infraestrutura", "nuvem:deploy-producao"]
        state = systems.state("tiago.prado@nimbus.dev")
        assert "plataforma" in state["github"] and "infraestrutura" not in state["github"]
        assert "deploy-producao" not in state["nuvem"]
    # "Restart": a brand-new app and runner over the same var/ directory.
    with client_for(settings) as client:
        pid, pending = body["pedido_id"], body["pendencia"]["id"]
        assert client.get(f"/pedidos/{pid}").json()["pendencia"]["id"] == pending
        done = client.post(f"/pedidos/{pid}/respostas", json={"pendencia_id": pending, "resposta": {"aprovado": True}}).json()
        assert done["situacao"] == "concluido"
        assert "github:infraestrutura" in done["acessos"]["criados"]
        calls = len(systems.log)
        assert client.post(f"/pedidos/{pid}/respostas", json={"pendencia_id": pending, "resposta": {"aprovado": True}}).status_code == 409
        assert len(systems.log) == calls
        trail = client.get(f"/pedidos/{pid}/trilha").json()
        steps = [t["etapa"] for t in trail]
        assert {"pedido_extraido", "aprovacao_solicitada", "decisao_gestor", "chamada_sistema", "pedido_concluido"} <= set(steps)
    assert systems.state("tiago.prado@nimbus.dev")["nuvem"]["deploy-producao"] == 1


def test_refusal_and_failures(world):
    systems, _, settings = world
    systems.fail("chat", "indisponivel", 3)
    systems.fail("nuvem", "grava_e_falha", 1)
    with client_for(settings) as client:
        body = open_request(client, "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04.")
        done = client.post(
            f"/pedidos/{body['pedido_id']}/respostas", json={"pendencia_id": body["pendencia"]["id"], "resposta": {"aprovado": False}}
        ).json()
        assert done["situacao"] == "concluido"
    state = systems.state("beatriz.nunes@nimbus.dev")
    assert "infraestrutura" not in state["github"] and "deploy-producao" not in state["nuvem"]
    assert all(v == 1 for v in state["chat"].values()) and all(v == 1 for v in state["nuvem"].values())
    assert "duplicado" not in systems.effects()


def test_offboarding(world):
    systems, _, settings = world
    priscila = systems.state("priscila.alencar@nimbus.dev")
    systems.fail("email", "indisponivel", 2)
    with client_for(settings) as client:
        body = open_request(client, "Desligamento do Marcos Vieira, último dia 30/04.")
        assert body["situacao"] == "concluido"
        assert body["pedido"]["email"] == "marcos.vieira@nimbus.dev"
        assert "nuvem:deploy-producao" in body["acessos"]["revogados"]
    assert systems.state("marcos.vieira@nimbus.dev") == {"email": False, "github": [], "chat": {}, "nuvem": {}}
    assert systems.state("priscila.alencar@nimbus.dev") == priscila


def test_failure_is_reported_with_code(world):
    systems, _, settings = world
    systems.fail("github", "indisponivel", 100)
    settings = settings.model_copy(update={"retry_max_attempts": 2})
    with client_for(settings) as client:
        body = open_request(client, "Admissão da Carla Mendes, engenheira de software plena no time de Risco.")
        assert body["situacao"] == "falhou"
        assert body["erro"]["codigo"] == "E-SYSTEM-RETRIES-EXHAUSTED"


def test_404_and_operational_routes(world):
    _, _, settings = world
    with client_for(settings) as client:
        assert client.get("/pedidos/x").status_code == 404
        assert client.get("/pedidos/x/trilha").status_code == 404
        assert client.post("/pedidos/x/respostas", json={"pendencia_id": "a", "resposta": {}}).status_code == 404
        assert client.post("/pedidos", json={}).status_code == 422
        assert client.get("/health").json()["versao"] == "1.0.0"
        assert "pipeline_requests_opened_total" in client.get("/metrics").text
        spec = client.get("/openapi.json").json()
        assert spec["info"]["version"] == "1.0.0"
        assert {"/pedidos", "/pedidos/{pedido_id}", "/pedidos/{pedido_id}/respostas", "/pedidos/{pedido_id}/trilha"} <= set(spec["paths"])
        assert client.get("/docs").status_code == 200


def test_transient_model_error_recovered_by_retry_does_not_fail_request(world, monkeypatch):
    """A 429 on the first model call is retried by the node; the request must end `concluido`."""
    from access_pipeline.agents.offline_model import OfflineRulesLlm

    original = OfflineRulesLlm.generate_content_async
    calls = {"n": 0}

    async def flaky(self, llm_request, stream=False):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: Generate content requests per minute limit exceeded on Free Tier.")
        async for response in original(self, llm_request, stream):
            yield response

    monkeypatch.setattr(OfflineRulesLlm, "generate_content_async", flaky)
    _, _, settings = world
    with client_for(settings) as client:
        body = open_request(client, "Desligamento do Marcos Vieira, último dia 30/04.")
        assert calls["n"] >= 2
        assert body["situacao"] == "concluido", body
        assert "erro" not in body


def test_model_error_without_recovery_fails_with_code_and_hint(world, monkeypatch):
    from access_pipeline.agents.offline_model import OfflineRulesLlm

    async def always_quota(self, llm_request, stream=False):
        raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
        yield  # pragma: no cover - makes this an async generator

    monkeypatch.setattr(OfflineRulesLlm, "generate_content_async", always_quota)
    _, _, settings = world
    settings = settings.model_copy(update={"extractor_max_attempts": 1})
    with client_for(settings) as client:
        body = open_request(client, "Desligamento do Marcos Vieira, último dia 30/04.")
        assert body["situacao"] == "falhou"
        assert body["erro"]["codigo"] == "E-GEMINI-QUOTA", body["erro"]
        assert body["erro"]["dica"]
