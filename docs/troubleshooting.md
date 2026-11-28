# Solução de problemas

<!-- TOC -->

- [Solução de problemas](#solução-de-problemas)
  - [Códigos de erro](#códigos-de-erro)
  - [Problemas comuns](#problemas-comuns)

<!-- TOC -->

Toda falha traz um **código estável** (`E-...`), uma mensagem e uma **dica** de causa raiz. Os códigos aparecem na resposta da API (`erro.codigo` quando `situacao = falhou`), na trilha (`pedido_falhou`), nos logs e na saída do `make`.

> **Analogia:** os códigos funcionam como as **luzes do painel do carro**: cada uma aponta um problema específico e o que verificar primeiro.

## Códigos de erro

| Código | Onde aparece | Causa provável | O que fazer |
|---|---|---|---|
| `E-GEMINI-KEY-MISSING` | Start da API, pedido | `GOOGLE_API_KEY` vazia ou recusada | Preencha a chave do Google AI Studio no `.env` |
| `E-GEMINI-QUOTA` | Pedido (`falhou`) | Cota diária/por minuto do modelo esgotada (HTTP 429) | Espere a cota renovar ou troque `EXTRACTOR_MODEL` |
| `E-GEMINI-ERROR` | Pedido (`falhou`) | Modelo inexistente, tempo esgotado ou erro do serviço | Confira o nome do modelo e veja `detalhes.causa` |
| `E-MCP-UNREACHABLE` | Pedido (`falhou`) | Diretório MCP fora do ar | `uv run nimbus-diretorio`; `NIMBUS_DIRETORIO_URL` termina em `/mcp` |
| `E-NIMBUS-UNREACHABLE` | Pedido (`falhou`) | Sistemas fora do ar | `uv run nimbus-sistemas` |
| `E-SYSTEM-RETRIES-EXHAUSTED` | Pedido (`falhou`) | Um sistema seguiu falhando após todas as tentativas | `GET /admin/falhas`; aumente `RETRY_MAX_ATTEMPTS` |
| `E-SYSTEM-UNEXPECTED-RESPONSE` | Pedido (`falhou`) | Status HTTP inesperado (ex.: 422) | Veja `detalhes.resposta`; confira a versão da Nimbus |
| `E-PENDING-MISMATCH` | `409` | Pendência inexistente ou já respondida | `GET /pedidos/{id}` mostra a pendência atual |
| `E-INVALID-ANSWER` | `422` | Formato da resposta não bate com o tipo da pendência | `{"texto": ...}` para `dado_faltante`, `{"aprovado": bool}` para `aprovacao` |
| `E-REQUEST-NOT-FOUND` | `404` | `pedido_id` não existe | Confira o id |
| `E-PORT-IN-USE` | Start da API / `make up` | Porta ocupada | Encerre o processo ou troque a variável (ex.: `API_PORT`) |
| `E-CONFIG` | Start da API | Valor inválido no `.env` | Compare com o `.env.example` |
| `E-POLICY` | Pedido (`falhou`) | `politica.json` ausente ou inválido | Rode a partir da raiz ou ajuste `DATA_DIR` |
| `E-WORKFLOW-ERROR` | Pedido (`falhou`) | Um nó do workflow do ADK falhou e não se recuperou nas novas tentativas | Veja `detalhes.causa`, a trilha e os logs da API |
| `E-WORKFLOW-INCOMPLETE` | Pedido (`falhou`) | O fluxo terminou sem concluir nem pausar | Veja a trilha e os logs da API |
| `E-DEPENDENCY` | Log no start | Sistemas/diretório ainda não estavam no ar | Suba a Nimbus antes de abrir pedidos (é só aviso) |
| `E-GATEWAY` | Logs do `nimbus-gateway` | Serviço Nimbus ainda não escuta em 127.0.0.1 | `make ps`; aguarde o healthcheck |
| `E-OTEL` | Log no start | Falha ao configurar OpenTelemetry | A API segue sem traces; confira `OTEL_EXPORTER_OTLP_ENDPOINT` |
| `E-TEST` | pytest | Stack/API não respondeu | `make up` ou `uv run nimbus-sistemas` |

## Problemas comuns

**`make up` diz que a porta está em uso.** A mensagem informa a porta, o processo e a variável. Troque a variável no `.env` (veja [configuracao.md](configuracao.md#portas-e-como-trocá-las)).

**O pedido demora.** Cada escrita nos sistemas leva cerca de 800 ms de propósito, e a latência do Gemini varia por modelo. O dashboard *ADK e LLM* mostra a latência p95 por modelo.

**Esgotou a cota no meio do fluxo do avaliador.** Use um modelo para desenvolver e outro para validar (o padrão é configurável em `EXTRACTOR_MODEL`). Para testes automatizados sem cota: `EXTRACTOR_MODEL=offline-rules`.

**Limites do plano gratuito do Gemini.** Em 28/11/2026, a chave do plano gratuito devolveu 429 com dois limites **por modelo**: cerca de **5 requisições por minuto** e **20 por dia** (os valores mudam, veja <https://aistudio.google.com/docs/rate-limits>). O fluxo do avaliador faz cerca de 10 chamadas ao modelo em menos de um minuto:

- O limite **por minuto** é absorvido pelas novas tentativas do agente (`EXTRACTOR_MAX_ATTEMPTS`, espera de até 30 s), e o pedido termina normalmente. A tentativa que falhou aparece só como aviso no log.
- O limite **diário** não se recupera com novas tentativas: o pedido termina em `falhou` com `E-GEMINI-QUOTA`. Troque `EXTRACTOR_MODEL` (a cota é separada por modelo) ou espere a renovação.

**Quero começar do zero.** `make clean` apaga volumes e `var/`. Sem Docker, pare a API e apague `var/*.db`.

**Logs úteis.** `make logs SERVICE=api`, `var/api.log` (`make run-local`), `var/test-api.log` (testes de integração sem Docker) ou o Grafana → *Esteira de acessos – logs e traces*.
