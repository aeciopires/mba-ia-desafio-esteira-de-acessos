# API

<!-- TOC -->

- [API](#api)
  - [Swagger / OpenAPI](#swagger--openapi)
  - [Contrato](#contrato)
    - [Objeto do pedido](#objeto-do-pedido)
  - [Exemplos com `curl`](#exemplos-com-curl)
  - [Fluxo de uma chamada](#fluxo-de-uma-chamada)

<!-- TOC -->

A API responde em `http://localhost:8000` (porta configurável em `API_PORT`). Todas as rotas recebem e devolvem JSON.

> **Analogia:** a API é o **balcão de atendimento**. Você entrega um pedido, recebe um número de protocolo (`pedido_id`) e, se o balcão precisar de algo de você, ele devolve uma **pendência** com um número próprio, que você usa para responder.

## Swagger / OpenAPI

- Swagger UI: <http://localhost:8000/docs> (botão **Try it out** em cada rota, com exemplos prontos do fluxo do avaliador)
- ReDoc: <http://localhost:8000/redoc>
- Especificação: <http://localhost:8000/openapi.json> (versão = arquivo `VERSION`)

## Contrato

| Rota | Sucesso | Erros |
|---|---|---|
| `POST /pedidos` `{"texto": "..."}` | `201` + objeto do pedido | `422` corpo inválido |
| `POST /pedidos/{pedido_id}/respostas` `{"pendencia_id": "...", "resposta": {...}}` | `200` + objeto do pedido | `404` pedido não existe · `409` pendência inexistente/já respondida · `422` resposta no formato errado |
| `GET /pedidos/{pedido_id}` | `200` + objeto do pedido | `404` |
| `GET /pedidos/{pedido_id}/trilha` | `200` lista `{horario, etapa, detalhe}` | `404` |

Rotas operacionais: `GET /health` (vida + versão), `GET /ready` (sistemas e diretório alcançáveis), `GET /metrics` (Prometheus).

### Objeto do pedido

```json
{
  "pedido_id": "4f8a3c1e-...",
  "situacao": "concluido",
  "pendencia": null,
  "pedido": {"tipo": "admissao", "pessoa": "Carla Mendes", "time": "risco", "cargo": "engenheiro-de-software", "nivel": "pleno", "email": "carla.mendes@nimbus.dev"},
  "acessos": {"criados": ["chat:avisos", "chat:geral", "chat:risco", "email:carla.mendes@nimbus.dev", "github:risco", "nuvem:deploy-homolog", "nuvem:leitura-basica", "nuvem:risco-leitura"], "revogados": []}
}
```

- `situacao`: `aguardando_resposta`, `concluido` ou `falhou`. Quando é `falhou`, vem também `erro` com `codigo`, `erro` e `dica` (veja [troubleshooting.md](troubleshooting.md)).
- `pendencia`: `null` ou `{id, tipo, mensagem, ...}`. `tipo` é `dado_faltante` (com `problemas`) ou `aprovacao` (com `gestor`, `acessos_sensiveis` e `time`).
- Itens de `criados`/`revogados`: `sistema:recurso`.

## Exemplos com `curl`

```bash
# 1) pedido completo
curl -s -X POST localhost:8000/pedidos -H 'content-type: application/json' \
  -d '{"texto": "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03."}'

# 2) pedido sem time -> pendência dado_faltante
R=$(curl -s -X POST localhost:8000/pedidos -H 'content-type: application/json' \
  -d '{"texto": "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem."}')
ID=$(echo "$R" | python3 -c 'import json,sys; print(json.load(sys.stdin)["pedido_id"])')
PEND=$(echo "$R" | python3 -c 'import json,sys; print(json.load(sys.stdin)["pendencia"]["id"])')
curl -s -X POST "localhost:8000/pedidos/$ID/respostas" -H 'content-type: application/json' \
  -d "{\"pendencia_id\": \"$PEND\", \"resposta\": {\"texto\": \"É do time de Dados\"}}"

# 3) aprovação
curl -s -X POST "localhost:8000/pedidos/$ID/respostas" -H 'content-type: application/json' \
  -d '{"pendencia_id": "aprovacao-xxxxxxxx", "resposta": {"aprovado": true}}'

# 4) consultar o pedido e a trilha
curl -s "localhost:8000/pedidos/$ID"
curl -s "localhost:8000/pedidos/$ID/trilha"
```

## Fluxo de uma chamada

```mermaid
flowchart LR
    A[POST /pedidos] --> B[PipelineService.open_request]
    B --> C[cria sessão ADK + linha em requests]
    C --> D[Runner.run_async]
    D --> E{evento de pausa?}
    E -- sim --> F[grava pendência<br/>situacao=aguardando_resposta]
    E -- não, state.outcome --> G[situacao=concluido]
    E -- exceção --> H[situacao=falhou + erro com código]
    F & G & H --> I[resposta JSON com os 5 campos]
```

Implementação: [app.py › create_app](../access_pipeline/api/app.py#L75), [service.py › PipelineService](../access_pipeline/api/service.py#L64), contrato em [schemas.py › RequestView](../access_pipeline/api/schemas.py#L58).
