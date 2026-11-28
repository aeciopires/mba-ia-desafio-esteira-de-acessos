# Arquitetura

<!-- TOC -->

- [Arquitetura](#arquitetura)
  - [Visão geral: a fábrica](#visão-geral-a-fábrica)
  - [O grafo do workflow: a linha de montagem](#o-grafo-do-workflow-a-linha-de-montagem)
    - [Cada nó e o motivo da escolha](#cada-nó-e-o-motivo-da-escolha)
    - [Por que um agente só](#por-que-um-agente-só)
  - [Do pedido à resposta: o Runner](#do-pedido-à-resposta-o-runner)
  - [Classes principais](#classes-principais)
  - [Modelo de dados (SQLite)](#modelo-de-dados-sqlite)
  - [Estrutura de pastas](#estrutura-de-pastas)

<!-- TOC -->

Este documento explica como a esteira foi montada e por que cada peça está onde está. Ele foi escrito para quem está começando: cada diagrama vem com uma analogia.

## Visão geral: a fábrica

> **Analogia:** a esteira é uma **fábrica com recepção**. O RH entrega um bilhete na recepção (API). O recepcionista (agente) transcreve o bilhete para um formulário padrão e confere o cadastro oficial (diretório MCP). O gerente de produção (workflow) consulta o manual (política) e manda as ordens para quatro bancadas (sistemas) ao mesmo tempo. O supervisor (gestor) assina as peças perigosas. Tudo vai para a caixa-preta (trilha de auditoria).

```mermaid
flowchart TB
    subgraph Cliente
        RH([RH])
        GE([Gestor])
    end
    subgraph API["API (FastAPI) · access_pipeline/api"]
        RT[Rotas do contrato<br/>/pedidos · /respostas · /trilha]
        SV[PipelineService<br/>dirige o Runner]
        SW[Swagger /docs · /metrics · /health]
    end
    subgraph ADK["Google ADK 2 · access_pipeline/workflow"]
        RN[Runner + App resumível]
        WF[Workflow: grafo de nós]
        AG[LlmAgent extractor]
        PL[Plugins: AuditPlugin · MetricsPlugin]
    end
    subgraph Codigo["Código determinístico"]
        VA[validation.py<br/>confere no diretório]
        PO[policy/engine.py<br/>calcula acessos]
        CL[systems/*.py<br/>clientes idempotentes]
    end
    subgraph Nimbus["Mundo externo (pasta nimbus/, intocada)"]
        DIR[(Diretório MCP :8765)]
        SIS[(Sistemas :8100<br/>e-mail · GitHub · chat · nuvem)]
    end
    subgraph Disco["var/ (SQLite)"]
        SE[(adk-sessions.db<br/>eventos e estado do ADK)]
        PE[(access-pipeline.db<br/>pedidos e trilha)]
    end
    RH --> RT
    GE --> RT
    RT --> SV --> RN --> WF
    WF --> AG
    WF --> VA --> DIR
    WF --> PO
    WF --> CL --> SIS
    RN --- PL
    RN --> SE
    SV --> PE
    PL --> PE
    CL -. cada tentativa .-> PE
```

## O grafo do workflow: a linha de montagem

> **Analogia:** o grafo é o **mapa da linha de montagem**. Cada caixa é uma estação. Uma seta comum leva o produto adiante. Uma seta com rótulo é um **desvio** (o produto segue só por um caminho). Quando uma estação aponta para várias ao mesmo tempo, ela **divide o trabalho** entre bancadas paralelas. A estação de junção (`JoinNode`) só libera o produto quando **todas** as bancadas devolvem sua parte.

O grafo é montado em [graph.py › build_workflow](../access_pipeline/workflow/graph.py#L27):

```mermaid
flowchart TD
    S((START)) --> R[receive_request]
    R --> X[extractor<br/>LlmAgent]
    X --> V{validate_request}
    V -- "ask (faltou dado / não existe)" --> Q[ask_hr<br/>RequestInput]
    Q -- "resposta do RH + diálogo" --> X
    V -- "retry (saída vazia do modelo)" --> X
    V -- admissao --> P[apply_policy]
    V -- desligamento --> FO((fan-out))
    P --> FA((fan-out))
    FA --> E1[provision_email]
    FA --> E2[provision_github]
    FA --> E3[provision_chat]
    FA --> E4[provision_cloud]
    FA --> A[approval_gate<br/>RequestInput]
    E1 & E2 & E3 & E4 & A --> J1[join_admission]
    FO --> D1[revoke_email]
    FO --> D2[revoke_github]
    FO --> D3[revoke_chat]
    FO --> D4[revoke_cloud]
    D1 & D2 & D3 & D4 --> J2[join_offboarding]
    J1 --> F[finalize]
    J2 --> F
```

### Cada nó e o motivo da escolha

| Nó | Tipo | Arquivo | Motivo |
|---|---|---|---|
| `receive_request` | `FunctionNode` | [nodes.py › receive_request](../access_pipeline/workflow/nodes.py#L58) | Busca o catálogo de times, cargos e níveis **pelo MCP** e o coloca no estado da sessão (`directory_catalog`), que é injetado na instrução do agente |
| `extractor` | `LlmAgent` | [extractor.py › build_extractor](../access_pipeline/agents/extractor.py#L23) | O único passo não determinístico. Usa `output_schema=ExtractedRequest`, `temperature=0`, `include_contents="none"` (só vê a entrada atual) e `RetryConfig` para falhas transitórias do Gemini |
| `validate_request` | `FunctionNode` | [nodes.py › validate_request](../access_pipeline/workflow/nodes.py#L71) | Confere cada campo no diretório via MCP ([validation.py › validate_extracted](../access_pipeline/workflow/validation.py#L48)). Roteia para `ask`, `retry`, `admissao` ou `desligamento` |
| `ask_hr` | `@node(rerun_on_resume=True)` | [nodes.py › ask_hr](../access_pipeline/workflow/nodes.py#L105) | Emite `RequestInput` (`dado_faltante`). Na retomada, junta a resposta ao diálogo e devolve ao agente |
| `apply_policy` | `FunctionNode` | [nodes.py › apply_policy](../access_pipeline/workflow/nodes.py#L132) | Garantia 1: a lista de acessos sai de `politica.json`, em código |
| `provision_*` | `FunctionNode` × 4 | [nodes.py › _provision_branch](../access_pipeline/workflow/nodes.py#L143) | Um ramo por sistema, para que os quatro rodem em paralelo |
| `approval_gate` | `@node(rerun_on_resume=True)` | [nodes.py › approval_gate](../access_pipeline/workflow/nodes.py#L175) | Pausa apenas o próprio ramo; aprovado, cria os sensíveis (GitHub e nuvem em paralelo) |
| `revoke_*` | `FunctionNode` × 4 | [nodes.py › _revoke_branch](../access_pipeline/workflow/nodes.py#L231) | Revogação paralela, sempre filtrada pelo e-mail da pessoa |
| `join_admission` / `join_offboarding` | `JoinNode` | [graph.py › build_workflow](../access_pipeline/workflow/graph.py#L27) | Espera todos os ramos antes de concluir |
| `finalize` | `FunctionNode` | [nodes.py › finalize](../access_pipeline/workflow/nodes.py#L263) | Consolida `criados`/`revogados` e grava o resultado |

### Por que um agente só

- **Cota e latência:** o fluxo do avaliador já faz dezenas de chamadas, e um agente só, sem ferramentas, faz uma chamada por leitura.
- **Previsibilidade:** com o catálogo injetado na instrução e o `output_schema`, o modelo só precisa *ler*. Conferir no diretório é trabalho de código.
- **MCP continua obrigatório:** todas as consultas ao diretório passam pelo [mcp_client.py › DirectoryClient](../access_pipeline/directory/mcp_client.py#L27) e aparecem em `var/diretorio-consultas.log`.

## Do pedido à resposta: o Runner

> **Analogia:** o `Runner` é o **gerente de turno**. A cada chamada da API, ele põe a linha para andar até o produto ficar pronto ou parar numa estação que espera alguém (RH ou gestor). Quando para, anota em que ponto parou (sessão em SQLite), para que o próximo turno continue dali, mesmo que a fábrica tenha sido desligada.

```mermaid
sequenceDiagram
    autonumber
    participant RH
    participant API as API (PipelineService)
    participant R as ADK Runner
    participant WF as Workflow
    participant DB as SQLite (var/)
    RH->>API: POST /pedidos {texto}
    API->>DB: cria sessão (state.pedido_id) e pedido
    API->>R: run_async(new_message=texto)
    R->>WF: executa nós
    alt chegou ao fim
        WF-->>R: finalize (state.outcome)
        R-->>API: eventos
        API->>DB: situacao=concluido
    else parou em RequestInput
        WF-->>R: evento com long_running_tool_ids
        R-->>API: eventos (pausa)
        API->>DB: situacao=aguardando_resposta, pendencia, invocation_id
    end
    API-->>RH: 201 {pedido_id, situacao, pendencia, pedido, acessos}
    RH->>API: POST /pedidos/{id}/respostas {pendencia_id, resposta}
    API->>DB: claim_pending (atômico, senão 409)
    API->>R: run_async(function_response, invocation_id)
    R->>WF: retoma só o nó pausado
```

## Classes principais

```mermaid
classDiagram
    class Settings {
      +google_api_key
      +extractor_model
      +api_port
      +nimbus_systems_url
      +nimbus_directory_url
      +retry_max_attempts
      +offboarding_retry_max_attempts
    }
    class Runtime {
      +settings: Settings
      +store: PipelineStore
      +directory: DirectoryClient
      +clients: SystemClients
      +policy: dict
      +audit(etapa, detalhe)
    }
    class PipelineService {
      +open_request(texto)
      +answer(pedido_id, pendencia_id, resposta)
      +view(pedido_id)
      +trail(pedido_id)
      -_run(message, invocation_id)
    }
    class PipelineStore {
      +create_request()
      +update_request()
      +claim_pending()
      +add_event()
      +list_events()
    }
    class DirectoryClient {
      +list_teams()
      +get_team()
      +list_roles()
      +get_employee()
    }
    class SystemsTransport {
      +read()
      +write(ok, policy)
    }
    class SystemClients {
      +email: EmailClient
      +github: GithubClient
      +chat: ChatClient
      +cloud: CloudClient
    }
    class AccessPlan {
      +email
      +team
      +level
      +regular: list~Access~
      +sensitive: list~Access~
    }
    class ExtractedRequest {
      +tipo
      +pessoa
      +time
      +cargo
      +nivel
    }
    class AuditPlugin
    class MetricsPlugin
    Runtime --> Settings
    Runtime --> PipelineStore
    Runtime --> DirectoryClient
    Runtime --> SystemClients
    SystemClients --> SystemsTransport
    PipelineService --> Runtime
    PipelineService --> PipelineStore
    AuditPlugin --> PipelineStore
    AccessPlan "1" o-- "*" Access
```

## Modelo de dados (SQLite)

> **Analogia:** `requests` é a **ficha do pedido**, sempre com a situação atual. `audit_events` é o **livro de ocorrências**: só recebe linhas novas e nada é apagado. As sessões do ADK ficam em outro arquivo (`adk-sessions.db`), gerenciado pelo próprio framework.

```mermaid
erDiagram
    requests ||--o{ audit_events : "tem"
    requests {
        text pedido_id PK
        text session_id "id da sessão ADK"
        text texto "pedido original"
        text situacao "aguardando_resposta | concluido | falhou"
        json pendencia "pendência aberta ou null"
        json pedido "pedido estruturado"
        json criados
        json revogados
        json erro
        text invocation_id "para retomar a pausa"
    }
    audit_events {
        int id PK
        text pedido_id FK
        text horario
        text etapa
        json detalhe
    }
```

## Estrutura de pastas

```
access_pipeline/
├── agents/       # LlmAgent extractor, prompts, schema e modelo offline (só testes)
├── api/          # FastAPI (app.py), contrato (schemas.py) e PipelineService (service.py)
├── directory/    # cliente MCP do diretório
├── plugins/      # AuditPlugin e MetricsPlugin (hooks do ADK)
├── policy/       # política em código e regra do e-mail
├── store/        # SQLite: pedidos e trilha
├── systems/      # transporte HTTP com retentativa e clientes idempotentes dos 4 sistemas
├── workflow/     # grafo (graph.py), nós (nodes.py) e validação no diretório
├── config.py     # variáveis de ambiente
├── errors.py     # erros com código e dica de causa raiz
├── main.py       # `uv run access-pipeline-api`
├── runtime.py    # serviços compartilhados entre nós, plugins e API
├── telemetry.py  # métricas Prometheus e OpenTelemetry
└── version.py    # lê o arquivo VERSION
```
