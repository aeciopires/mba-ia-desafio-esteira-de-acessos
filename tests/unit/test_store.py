"""Persistence of requests, pending items and the audit trail (survives restarts)."""

from access_pipeline.store.db import PipelineStore


async def test_pending_claim_is_single_use(tmp_path):
    store = PipelineStore(tmp_path / "p.db")
    await store.init()
    await store.create_request("p1", "p1", "texto")
    await store.update_request("p1", situacao="aguardando_resposta", pendencia={"id": "a1", "tipo": "aprovacao"})
    assert await store.claim_pending("p1", "outro") is None
    assert (await store.claim_pending("p1", "a1"))["id"] == "a1"
    assert await store.claim_pending("p1", "a1") is None
    await store.restore_pending("p1", {"id": "a1", "tipo": "aprovacao"})
    assert (await store.count_pending()) == {"aprovacao": 1}


async def test_trail_persists_across_instances(tmp_path):
    first = PipelineStore(tmp_path / "p.db")
    await first.init()
    await first.create_request("p1", "p1", "texto")
    await first.add_event("p1", "pedido_recebido", {"texto": "olá"})
    await first.add_event("p1", "decisao_gestor", {"decisao": "aprovado"})
    second = PipelineStore(tmp_path / "p.db")
    await second.init()
    events = await second.list_events("p1")
    assert [e["etapa"] for e in events] == ["pedido_recebido", "decisao_gestor"]
    assert events[0]["detalhe"] == {"texto": "olá"}
    assert (await second.get_request("p1"))["criados"] == []
    assert await second.get_request("nada") is None
