# Limitações encontradas e contornos

<!-- TOC -->

- [Limitações encontradas e contornos](#limitações-encontradas-e-contornos)
  - [1. `DatabaseSessionService` exige SQLAlchemy assíncrono](#1-databasesessionservice-exige-sqlalchemy-assíncrono)
  - [2. Responder uma pausa fora do `adk web`](#2-responder-uma-pausa-fora-do-adk-web)
  - [3. A saída do agente não chega ao plugin como saída de nó](#3-a-saída-do-agente-não-chega-ao-plugin-como-saída-de-nó)
  - [4. Pausa só do ramo e retomada com ids estáveis](#4-pausa-só-do-ramo-e-retomada-com-ids-estáveis)
  - [5. Estado escrito antes de um `RequestInput` não é persistido](#5-estado-escrito-antes-de-um-requestinput-não-é-persistido)
  - [6. Jaeger 2.21+ removeu a API HTTP usada pelo Grafana](#6-jaeger-221-removeu-a-api-http-usada-pelo-grafana)
  - [7. Serviços da Nimbus presos em `127.0.0.1` no Docker](#7-serviços-da-nimbus-presos-em-127001-no-docker)
  - [8. Concorrência e reinício no meio do provisionamento](#8-concorrência-e-reinício-no-meio-do-provisionamento)

<!-- TOC -->

O enunciado pede que limitações do framework sejam documentadas junto com o contorno adotado, em vez de abandonar a garantia. Esta é a lista, confirmada no código-fonte do `google-adk==2.14.1`.

## 1. `DatabaseSessionService` exige SQLAlchemy assíncrono

`DatabaseSessionService` exige o extra `google-adk[db]` (SQLAlchemy + greenlet). **Contorno:** usamos `SqliteSessionService` (`google.adk.sessions.sqlite_session_service`), que depende só de `aiosqlite` (já é dependência do ADK) e grava os eventos em `var/adk-sessions.db`. A retomada após reinício foi validada nos testes (unitário `test_approval_survives_restart_and_409_on_repeat` e passo 7 da integração).

## 2. Responder uma pausa fora do `adk web`

Não existe uma rota pronta para isso. **Contorno:** a pausa é um evento com `long_running_tool_ids` e uma `FunctionCall` `adk_request_input`. A API guarda o `interrupt_id` como `pendencia.id` e o `invocation_id`. Para responder, envia `types.Part(function_response=FunctionResponse(id=pendencia_id, name="adk_request_input", response=...))` com `runner.run_async(..., invocation_id=...)`. O nó com `rerun_on_resume=True` lê a resposta em `ctx.resume_inputs[interrupt_id]` ([service.py › answer](../access_pipeline/api/service.py#L88)).

## 3. A saída do agente não chega ao plugin como saída de nó

A trilha não pode depender só do plugin. **Contorno:** o nó `validate_request` grava `pedido_extraido` na trilha a partir de `state["extracted"]` (o `output_key` do agente). O [audit_plugin.py › AuditPlugin](../access_pipeline/plugins/audit_plugin.py#L26) fica com o que só o framework vê: chamadas ao modelo, tokens e erros.

## 4. Pausa só do ramo e retomada com ids estáveis

Um nó que espera humano pausa só o próprio ramo (os irmãos terminam), e a retomada reexecuta só o nó pausado. Isso foi confirmado em teste: os ramos `provision_*` **não** rodam de novo depois da aprovação. Os ids das pendências são determinísticos (`rh-<pedido>-<n>`, `aprovacao-<pedido>`), então a reexecução do nó gera o mesmo id.

## 5. Estado escrito antes de um `RequestInput` não é persistido

Quando um nó gerador emite `RequestInput`, o `state_delta` acumulado não vai junto no evento. **Contorno:** os nós de pausa só escrevem estado **depois** da retomada, e os dados que a pendência precisa mostrar (gestor, acessos sensíveis) vão no `payload` do `RequestInput`, que a API lê do evento.

## 6. Jaeger 2.21+ removeu a API HTTP usada pelo Grafana

O datasource Jaeger do Grafana 13 consulta `/api/services` e `/api/traces`, que deixaram de existir a partir do Jaeger 2.21 (só `/api/v3` continua). **Contorno:** fixamos `jaegertracing/jaeger:2.20.0`, a versão mais nova que ainda serve essa API (testado com 2.19 a 2.23). Ao atualizar, confira se o Grafana passou a usar a API v3 (toggle `jaegerEnableGrpcEndpoint`).

## 7. Serviços da Nimbus presos em `127.0.0.1` no Docker

`nimbus/` fixa `HOST = "127.0.0.1"` e não pode ser alterada, e portas publicadas pelo Docker não alcançam o loopback do container. **Contorno:** namespace de rede compartilhado e um gateway TCP em Python ([docker.md](docker.md)). O caminho principal do avaliador (`uv run`) não depende disso.

## 8. Concorrência e reinício no meio do provisionamento

Fora de escopo pelo enunciado: um pedido por vez, e o reinício só é testado durante uma espera humana. A API ainda serializa respostas do mesmo pedido com um `asyncio.Lock`. Como todas as escritas são idempotentes, refazer um provisionamento interrompido não duplicaria nada.
