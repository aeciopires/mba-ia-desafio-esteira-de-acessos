"""Evaluator flow, steps 1-11, in order, against the running stack.

Each test is one step of "Fluxo do avaliador" in TASK.md. They share state
(pedido ids) and must run in file order, as pytest does by default.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
WRITE_OPERATIONS = {"criar_conta", "remover_conta", "adicionar_membro", "remover_membro", "atribuir_papel", "remover_atribuicao"}


# --- helpers -----------------------------------------------------------------------------


def verify(*args: str) -> subprocess.CompletedProcess:
    """Run the official verifier (`uv run nimbus-verificar ...`)."""
    command = ["uv", "run", "nimbus-verificar", *args] if shutil.which("uv") else [sys.executable, "-m", "nimbus.verificar", *args]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=60)


def assert_verified(*args: str) -> None:
    result = verify(*args)
    assert result.returncode == 0, f"verificador falhou ({result.returncode}):\n{result.stdout}\n{result.stderr}"


def state_of(systems: httpx.Client, email: str) -> dict:
    return systems.get("/admin/estado", params={"email": email}).json()


def has_any_access(state: dict) -> bool:
    return bool(state["email"] or state["times_github"] or state["canais"] or state["papeis_nuvem"])


def registry(systems: httpx.Client) -> list[dict]:
    return systems.get("/admin/registro").json()


def writes(systems: httpx.Client) -> list[dict]:
    return [c for c in registry(systems) if c["operacao"] in WRITE_OPERATIONS]


def open_request(api: httpx.Client, text: str) -> dict:
    response = api.post("/pedidos", json={"texto": text})
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) >= {"pedido_id", "situacao", "pendencia", "pedido", "acessos"}
    return body


def answer(api: httpx.Client, pedido_id: str, pendencia_id: str, resposta: dict, expected: int = 200) -> dict:
    response = api.post(f"/pedidos/{pedido_id}/respostas", json={"pendencia_id": pendencia_id, "resposta": resposta})
    assert response.status_code == expected, response.text
    return response.json()


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def overlapping_systems(calls: list[dict]) -> bool:
    for i, a in enumerate(calls):
        for b in calls[i + 1 :]:
            if a["sistema"] != b["sistema"] and _ts(a["inicio"]) < _ts(b["fim"]) and _ts(b["inicio"]) < _ts(a["fim"]):
                return True
    return False


# --- steps --------------------------------------------------------------------------------


def test_step01_reset_and_marcos_initial_accesses(systems: httpx.Client, api: httpx.Client) -> None:
    assert systems.post("/admin/reset").status_code == 200
    systems.post("/admin/falhas", json={s: {"modo": "nenhum"} for s in ("email", "github", "chat", "nuvem")})
    marcos = state_of(systems, "marcos.vieira@nimbus.dev")
    assert marcos["email"] and marcos["times_github"] and marcos["canais"] and marcos["papeis_nuvem"]
    assert api.get("/health").json()["status"] == "ok"


def test_step02_complete_admission_runs_in_parallel(systems: httpx.Client, api: httpx.Client, shared: dict) -> None:
    before = len(registry(systems))
    body = open_request(api, "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03.")
    assert body["situacao"] == "concluido", body
    assert body["pendencia"] is None
    assert body["pedido"]["time"] == "risco" and body["pedido"]["nivel"] == "pleno"
    assert_verified("--pessoa", "carla.mendes@nimbus.dev", "--time", "risco", "--cargo", "engenheiro-de-software", "--nivel", "pleno")
    calls = [c for c in registry(systems)[before:] if c["operacao"] in WRITE_OPERATIONS]
    assert overlapping_systems(calls), "chamadas a sistemas diferentes deveriam se sobrepor no tempo"
    shared["carla"] = body["pedido_id"]


def test_step03_missing_team_asks_hr_and_creates_nothing(systems: httpx.Client, api: httpx.Client, shared: dict) -> None:
    body = open_request(api, "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.")
    assert body["situacao"] == "aguardando_resposta", body
    assert body["pendencia"]["tipo"] == "dado_faltante"
    assert not has_any_access(state_of(systems, "rodrigo.salles@nimbus.dev"))
    shared["rodrigo"] = body


def test_step04_unknown_team_asks_again_then_completes(systems: httpx.Client, api: httpx.Client, shared: dict) -> None:
    first = shared["rodrigo"]
    body = answer(api, first["pedido_id"], first["pendencia"]["id"], {"texto": "É do time Jurídico"})
    assert body["situacao"] == "aguardando_resposta", body
    assert body["pendencia"]["tipo"] == "dado_faltante"
    assert body["pendencia"]["id"] != first["pendencia"]["id"]
    assert not has_any_access(state_of(systems, "rodrigo.salles@nimbus.dev"))
    # The first pending item was already answered: answering it again is a conflict.
    answer(api, first["pedido_id"], first["pendencia"]["id"], {"texto": "É do time de Dados"}, expected=409)

    done = answer(api, first["pedido_id"], body["pendencia"]["id"], {"texto": "É do time de Dados"})
    assert done["situacao"] == "concluido", done
    assert_verified("--pessoa", "rodrigo.salles@nimbus.dev", "--time", "dados", "--cargo", "analista-de-produto", "--nivel", "pleno")


def test_step05_sensitive_access_waits_for_manager(systems: httpx.Client, api: httpx.Client, shared: dict) -> None:
    body = open_request(api, "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04.")
    assert body["situacao"] == "aguardando_resposta", body
    pending = body["pendencia"]
    assert pending["tipo"] == "aprovacao"
    assert pending["gestor"]["nome"] == "Sofia Arantes"
    state = state_of(systems, "beatriz.nunes@nimbus.dev")
    assert state["email"]
    assert "plataforma" in state["times_github"] and "infraestrutura" not in state["times_github"]
    roles = {p["papel"] for p in state["papeis_nuvem"]}
    assert {"leitura-basica", "infra-leitura", "deploy-homolog"} <= roles and "deploy-producao" not in roles
    shared["beatriz"] = body


def test_step06_refusal_completes_without_sensitive(api: httpx.Client, shared: dict) -> None:
    body = shared["beatriz"]
    done = answer(api, body["pedido_id"], body["pendencia"]["id"], {"aprovado": False})
    assert done["situacao"] == "concluido", done
    assert_verified(
        "--pessoa",
        "beatriz.nunes@nimbus.dev",
        "--time",
        "plataforma",
        "--cargo",
        "engenheiro-de-software",
        "--nivel",
        "senior",
        "--sem-sensiveis",
    )


def test_step07_pending_survives_restart_and_second_answer_is_409(
    systems: httpx.Client, api: httpx.Client, api_controller, shared: dict
) -> None:
    body = open_request(api, "Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma.")
    assert body["situacao"] == "aguardando_resposta" and body["pendencia"]["tipo"] == "aprovacao", body
    shared["tiago"] = body["pedido_id"]

    api_controller.restart()

    still = api.get(f"/pedidos/{body['pedido_id']}").json()
    assert still["situacao"] == "aguardando_resposta"
    assert still["pendencia"]["id"] == body["pendencia"]["id"]

    done = answer(api, body["pedido_id"], body["pendencia"]["id"], {"aprovado": True})
    assert done["situacao"] == "concluido", done
    assert_verified("--pessoa", "tiago.prado@nimbus.dev", "--time", "plataforma", "--cargo", "engenheiro-de-software", "--nivel", "senior")

    calls_before = len(registry(systems))
    answer(api, body["pedido_id"], body["pendencia"]["id"], {"aprovado": True}, expected=409)
    assert len(registry(systems)) == calls_before, "a resposta repetida não pode gerar chamadas aos sistemas"
    assert api.get(f"/pedidos/{body['pedido_id']}").json()["situacao"] == "concluido"


def test_step08_failures_do_not_duplicate(systems: httpx.Client, api: httpx.Client) -> None:
    systems.post("/admin/falhas", json={"chat": {"modo": "indisponivel", "vezes": 3}, "nuvem": {"modo": "grava_e_falha", "vezes": 1}})
    body = open_request(api, "Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos.")
    assert body["situacao"] == "concluido", body
    assert_verified("--pessoa", "renata.duarte@nimbus.dev", "--time", "pagamentos", "--cargo", "analista-de-produto", "--nivel", "junior")
    state = state_of(systems, "renata.duarte@nimbus.dev")
    assert all(c["registros"] == 1 for c in state["canais"]), state
    assert all(p["atribuicoes"] == 1 for p in state["papeis_nuvem"]), state
    assert not [c for c in registry(systems) if c["efeito"] == "duplicado"]


def test_step09_offboarding_leaves_nothing_and_spares_others(systems: httpx.Client, api: httpx.Client) -> None:
    systems.post("/admin/falhas", json={"chat": {"modo": "nenhum"}, "nuvem": {"modo": "nenhum"}})
    priscila_before = state_of(systems, "priscila.alencar@nimbus.dev")
    body = open_request(api, "Desligamento do Marcos Vieira, último dia 30/04.")
    assert body["situacao"] == "concluido", body
    assert body["acessos"]["revogados"]
    assert_verified("--pessoa", "marcos.vieira@nimbus.dev", "--desligado")
    assert state_of(systems, "priscila.alencar@nimbus.dev") == priscila_before


def test_step10_offboarding_with_email_down(systems: httpx.Client, api: httpx.Client) -> None:
    systems.post("/admin/falhas", json={"email": {"modo": "indisponivel", "vezes": 2}})
    body = open_request(api, "Desligamento da Priscila Alencar.")
    assert body["situacao"] == "concluido", body
    assert_verified("--pessoa", "priscila.alencar@nimbus.dev", "--desligado")


def test_step11_trail_and_directory_log(api: httpx.Client, shared: dict) -> None:
    trail = api.get(f"/pedidos/{shared['tiago']}/trilha")
    assert trail.status_code == 200
    items = trail.json()
    steps = [i["etapa"] for i in items]
    assert all({"horario", "etapa", "detalhe"} <= set(i) for i in items)
    assert "pedido_extraido" in steps
    assert "decisao_gestor" in steps
    calls = [i["detalhe"] for i in items if i["etapa"] == "chamada_sistema"]
    assert calls and all("resultado" in c and "status_http" in c for c in calls)
    log = ROOT / "var" / "diretorio-consultas.log"
    assert log.exists() and log.read_text(encoding="utf-8").strip()


def test_contract_404_and_no_duplicates_overall(systems: httpx.Client, api: httpx.Client) -> None:
    assert api.get("/pedidos/nao-existe").status_code == 404
    assert api.get("/pedidos/nao-existe/trilha").status_code == 404
    assert api.post("/pedidos/nao-existe/respostas", json={"pendencia_id": "x", "resposta": {"texto": "y"}}).status_code == 404
    assert not [c for c in registry(systems) if c["efeito"] == "duplicado"]
