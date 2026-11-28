# Fluxo do agente, do RH e do gestor

<!-- TOC -->

- [Fluxo do agente, do RH e do gestor](#fluxo-do-agente-do-rh-e-do-gestor)
  - [O agente extrator](#o-agente-extrator)
  - [Perguntas ao RH (dado faltante)](#perguntas-ao-rh-dado-faltante)
  - [Aprovação do gestor](#aprovação-do-gestor)
  - [Estados de um pedido](#estados-de-um-pedido)
  - [Modelo offline (só para testes)](#modelo-offline-só-para-testes)

<!-- TOC -->

## O agente extrator

> **Analogia:** o agente é um **estagiário muito bom de leitura**. Ele recebe o bilhete do RH e uma **lista oficial** de times, cargos e níveis, e preenche um formulário com campos fixos. Ele não decide nada: se o bilhete fala de um time que não está na lista, ele copia o nome como veio, e alguém (o código) confere.

- Definição: [extractor.py › build_extractor](../access_pipeline/agents/extractor.py#L23).
- Instrução: [prompts.py › EXTRACTOR_INSTRUCTION](../access_pipeline/agents/prompts.py#L8). O placeholder `{directory_catalog}` é preenchido pelo ADK com o estado da sessão.
- Saída: [schemas.py › ExtractedRequest](../access_pipeline/agents/schemas.py#L10) (`tipo`, `pessoa`, `time`, `cargo`, `nivel`), gravada em `state["extracted"]` (`output_key`).
- Entrada: [prompts.py › build_extractor_input](../access_pipeline/agents/prompts.py#L35) junta o pedido original com **todas** as perguntas e respostas anteriores, e a resposta mais recente prevalece.
- Robustez: `temperature=0`, `include_contents="none"` (o agente não "lembra" turnos antigos fora do que o código passa), `RetryConfig` para falhas transitórias do Gemini e a rota `retry` quando o modelo devolve vazio.

## Perguntas ao RH (dado faltante)

> **Analogia:** quando falta uma informação no bilhete, o recepcionista **liga para o RH** e anota a resposta no mesmo formulário. Nenhuma peça é fabricada enquanto o formulário estiver incompleto.

```mermaid
sequenceDiagram
    autonumber
    participant RH
    participant API
    participant X as extractor (LLM)
    participant V as validate_request
    participant M as Diretório (MCP)
    participant Q as ask_hr
    RH->>API: "Admissão do Rodrigo Salles como analista de produto pleno"
    API->>X: pedido + catálogo
    X-->>V: {tipo: admissao, pessoa, cargo, nivel, time: null}
    V->>M: listar_times / listar_cargos
    V-->>Q: rota "ask": "Qual é o time de Rodrigo Salles?"
    Q-->>API: RequestInput(dado_faltante)
    API-->>RH: aguardando_resposta (nada criado)
    RH->>API: {"texto": "É do time Jurídico"}
    API->>Q: retoma
    Q->>X: pedido + diálogo
    X-->>V: {time: "Jurídico"}
    V->>M: consultar_time("Jurídico") → não encontrado
    V-->>Q: "O time 'Jurídico' não existe... Times existentes: ..."
    API-->>RH: aguardando_resposta (nova pendência, nada criado)
    RH->>API: {"texto": "É do time de Dados"}
    API->>Q: retoma
    Q->>X: pedido + diálogo completo
    X-->>V: {time: "dados"}
    V->>M: consultar_time("dados") → encontrado
    V-->>API: segue para apply_policy → provisionamento
```

Regras de validação ([validation.py › validate_extracted](../access_pipeline/workflow/validation.py#L48)):

| Situação | Pergunta |
|---|---|
| Sem tipo | "O pedido é uma admissão ou um desligamento?" |
| Sem nome, ou só o primeiro nome | Pede o nome completo (o e-mail depende do sobrenome) |
| Time, cargo ou nível ausente | Pergunta o que falta, listando as opções do diretório |
| Time, cargo ou nível inexistente | Diz que o valor não existe e lista as opções |
| Desligamento de quem não está no diretório ou não está ativo | Pergunta quem deve ser desligado |

## Aprovação do gestor

> **Analogia:** o supervisor recebe um **pedido de assinatura** com o nome dele, o da pessoa e a lista do que é sensível. Enquanto ele não assina, as outras bancadas continuam trabalhando.

A pendência de aprovação traz:

```json
{
  "id": "aprovacao-1a2b3c4d",
  "tipo": "aprovacao",
  "mensagem": "Sofia Arantes, aprova os acessos sensíveis de Beatriz Nunes (github:infraestrutura, nuvem:deploy-producao)? ...",
  "gestor": {"id": "g3", "nome": "Sofia Arantes", "email": "sofia.arantes@nimbus.dev"},
  "acessos_sensiveis": ["github:infraestrutura", "nuvem:deploy-producao"],
  "time": "plataforma"
}
```

Resposta: `{"pendencia_id": "aprovacao-1a2b3c4d", "resposta": {"aprovado": true}}`. Respostas em formato errado recebem `422` e a pendência continua aberta.

## Estados de um pedido

> **Analogia:** como um **pedido de delivery**: em preparo, esperando você responder uma dúvida, entregue ou cancelado por problema.

```mermaid
stateDiagram-v2
    [*] --> em_andamento: POST /pedidos
    em_andamento --> aguardando_resposta: RequestInput (dado_faltante ou aprovacao)
    aguardando_resposta --> em_andamento: POST /respostas (pendência correta)
    aguardando_resposta --> aguardando_resposta: resposta com id errado → 409
    em_andamento --> concluido: finalize
    em_andamento --> falhou: erro não recuperável (com código e dica)
    concluido --> [*]
    falhou --> [*]
```

`em_andamento` é interno: as rotas sempre devolvem `aguardando_resposta`, `concluido` ou `falhou`, porque cada chamada só retorna quando o pedido conclui ou pausa.

## Modelo offline (só para testes)

`EXTRACTOR_MODEL=offline-rules` troca o Gemini por [offline_model.py › OfflineRulesLlm](../access_pipeline/agents/offline_model.py#L66), um leitor por regras e determinístico que cumpre o mesmo contrato (`LlmAgent` + `output_schema`). Ele existe para rodar a suíte completa sem chave e sem gastar cota. **Não é o padrão** e não deve ser usado em produção.
