# Esteira de acessos da Nimbus

<!-- TOC -->

- [Esteira de acessos da Nimbus](#esteira-de-acessos-da-nimbus)
  - [Arquitetura](#arquitetura)
  - [Garantias](#garantias)
  - [Como rodar](#como-rodar)
    - [Pré-requisitos](#pré-requisitos)
    - [Variáveis do `.env`](#variáveis-do-env)
    - [Opção A: só com `uv` (sem Docker, sem make)](#opção-a-só-com-uv-sem-docker-sem-make)
    - [Opção B: com `make` e Docker Compose (stack completa com observabilidade)](#opção-b-com-make-e-docker-compose-stack-completa-com-observabilidade)
    - [Testar rapidamente](#testar-rapidamente)

<!-- TOC -->

API em Python, construída com **Google ADK 2** e **Gemini**, que transforma pedidos de admissão e desligamento escritos em português pelo RH em **exatamente** os acessos previstos na política da Nimbus, criados **uma única vez**, **em paralelo** nos quatro sistemas, com **aprovação do gestor** para o que é sensível e com **trilha de auditoria** de tudo.

> **Em uma frase:** o modelo lê o pedido, a política decide o acesso e o código garante que ele aconteça uma vez só.

**Analogia.** Pense numa **linha de montagem**. O agente é o **recepcionista**, que lê o bilhete do RH e preenche um formulário padrão. O diretório (MCP) é o **cadastro oficial**, onde o recepcionista confere nomes e times. A política é o **manual da fábrica**, que diz quais peças cada pedido leva. Os quatro sistemas são **quatro bancadas** que trabalham ao mesmo tempo. O gestor é o **supervisor**, que assina as peças perigosas. A trilha é a **caixa-preta**, onde fica registrado tudo o que aconteceu.

| Documento | Para quê |
|---|---|
| [docs/arquitetura.md](docs/arquitetura.md) | Grafo do workflow, nós, agente, classes e banco, com diagramas |
| [docs/garantias.md](docs/garantias.md) | As cinco garantias em detalhe, com diagramas de sequência |
| [docs/fluxo-agentes.md](docs/fluxo-agentes.md) | Como o agente lê o pedido, pergunta ao RH e espera o gestor |
| [docs/api.md](docs/api.md) | Contrato da API, exemplos `curl` e Swagger |
| [docs/configuracao.md](docs/configuracao.md) | Variáveis de ambiente e portas |
| [docs/docker.md](docs/docker.md) | Docker Compose, rede, imagens multi-arquitetura e Colima |
| [docs/observabilidade.md](docs/observabilidade.md) | Prometheus, Grafana, Jaeger e Loki |
| [docs/testes.md](docs/testes.md) | Testes unitários e de integração |
| [docs/troubleshooting.md](docs/troubleshooting.md) | Códigos de erro e como resolver |
| [docs/limitacoes-adk.md](docs/limitacoes-adk.md) | Limitações encontradas e contornos |
| [docs/glossario.md](docs/glossario.md) | Termos explicados com analogias, para iniciantes |
| [REQUIREMENTS.md](REQUIREMENTS.md) | Pré-requisitos por sistema operacional |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Como contribuir |

## Arquitetura

```mermaid
flowchart LR
    RH([RH / gestor]) -- "JSON (HTTP)" --> API[API FastAPI<br/>access_pipeline/api]
    API --> RUN[ADK Runner + App<br/>resumível]
    RUN --> WF[Workflow ADK 2<br/>grafo de nós]
    WF --> AG[LlmAgent extractor<br/>Gemini + output_schema]
    WF -- "MCP (streamable HTTP)" --> DIR[(Diretório da Nimbus<br/>:8765/mcp)]
    WF --> POL[[Política em código<br/>dados/politica.json]]
    WF -- "4 ramos em paralelo" --> SYS[(Sistemas da Nimbus<br/>e-mail · GitHub · chat · nuvem<br/>:8100)]
    RUN --> SQL[(SQLite em var/<br/>sessões ADK · pedidos · trilha)]
    API -. métricas / traces / logs .-> OBS[Prometheus · Jaeger · Loki · Grafana]
```

O **grafo do workflow** ([graph.py › build_workflow](access_pipeline/workflow/graph.py#L27)):

```mermaid
flowchart TD
    S((START)) --> R[receive_request<br/><i>código: catálogo via MCP</i>]
    R --> X[extractor<br/><i>LlmAgent</i>]
    X --> V{validate_request<br/><i>código + MCP</i>}
    V -- ask --> Q[ask_hr<br/><i>RequestInput dado_faltante</i>]
    Q -- resposta do RH --> X
    V -- retry --> X
    V -- admissao --> P[apply_policy<br/><i>código: politica.json</i>]
    P --> E1[provision_email] & E2[provision_github] & E3[provision_chat] & E4[provision_cloud] & A[approval_gate<br/><i>RequestInput aprovacao</i>]
    E1 & E2 & E3 & E4 & A --> J1[join_admission<br/><i>JoinNode</i>]
    V -- desligamento --> D1[revoke_email] & D2[revoke_github] & D3[revoke_chat] & D4[revoke_cloud]
    D1 & D2 & D3 & D4 --> J2[join_offboarding<br/><i>JoinNode</i>]
    J1 --> F[finalize]
    J2 --> F
```

| Peça | O que faz | Por que assim |
|---|---|---|
| `receive_request` (código) | Guarda o texto, busca times, cargos e níveis **pelo MCP** e monta a entrada do agente | O agente escolhe entre ids reais do diretório, sem inventar |
| `extractor` (o único `LlmAgent`) | Lê o texto e devolve `ExtractedRequest` (`output_schema`): tipo, pessoa, time, cargo, nível | Só ler é não determinístico; um agente só gasta menos cota e varia menos |
| `validate_request` (código) | Confere cada valor **no diretório via MCP**; faltou ou não existe, roteia para `ask` | A validação é determinística e nunca chuta |
| `ask_hr` (código + `RequestInput`) | Pausa o pedido e pergunta ao RH; a resposta volta ao agente com todo o diálogo | Mostra o "nada é criado antes da resposta" no próprio grafo |
| `apply_policy` (código) | Calcula a lista de acessos a partir de `dados/politica.json` | Garantia 1: o modelo não participa |
| `provision_*` (4 nós) | Um ramo por sistema, todos disparados pela mesma aresta (fan-out) | Garantia 4: rodam em paralelo |
| `approval_gate` (código + `RequestInput`) | Pausa **só o próprio ramo** até o gestor decidir; aprovado, cria os sensíveis | Garantia 2: os irmãos não sensíveis seguem |
| `revoke_*` (4 nós) | Revogam tudo da pessoa em cada sistema, em paralelo | Garantia 5 |
| `join_*` (`JoinNode`) + `finalize` | Esperam todos os ramos e gravam o resultado | O pedido só conclui quando todos terminam |
| `AuditPlugin` / `MetricsPlugin` | Registram chamadas ao modelo, tokens e erros na trilha e no Prometheus | Hooks do ADK para o que só o framework vê |

Detalhes, diagrama de classes e modelo de dados: [docs/arquitetura.md](docs/arquitetura.md).

## Garantias

Cada garantia é implementada por **código determinístico**. O modelo só transforma o texto em um pedido estruturado, e esse pedido ainda é conferido no diretório antes de qualquer acesso.

| # | Garantia | Onde está no código | Por que não depende do modelo |
|---|---|---|---|
| 1 | **Quem decide acesso é a política** | [engine.py › compute_access_plan](access_pipeline/policy/engine.py#L98) soma `todos` + `por_time` + `por_nivel` e separa os sensíveis. O nó [nodes.py › apply_policy](access_pipeline/workflow/nodes.py#L132) a chama com time e nível **já validados no diretório** por [validation.py › validate_extracted](access_pipeline/workflow/validation.py#L48) | O agente só produz `ExtractedRequest` (tipo, pessoa, time, cargo, nível). A lista de acessos é calculada depois, em Python, a partir do JSON. O e-mail também sai de código: [email.py › build_email](access_pipeline/policy/email.py#L16) |
| 2 | **Nada sensível sem o gestor** | [nodes.py › approval_gate](access_pipeline/workflow/nodes.py#L175) emite `RequestInput` com o gestor do time (vindo do MCP) e os acessos sensíveis. A retomada fica em [service.py › answer](access_pipeline/api/service.py#L88) e o `409` em [db.py › claim_pending](access_pipeline/store/db.py#L99) | A pausa é um nó do grafo e a resposta só é aceita pela API. A sessão do ADK e o pedido ficam em SQLite (`var/`) e sobrevivem ao reinício. `claim_pending` consome a pendência de forma atômica, então a segunda resposta recebe `409` |
| 3 | **Cada acesso acontece uma vez só** | [http.py › write](access_pipeline/systems/http.py#L119) (retentativa só em falha transitória), [email.py › ensure_account](access_pipeline/systems/email.py#L16) (409 = já existe), [chat.py › ensure_member](access_pipeline/systems/chat.py#L32) (`Idempotency-Key` fixa por pedido), [cloud.py › ensure_role](access_pipeline/systems/cloud.py#L28) (lê antes de escrever e relê após erro) | Cada operação pode ser repetida sem efeito colateral. A nuvem não tem chave de idempotência, por isso o código nunca reenvia o `POST` às cegas: depois de um `504` ele **relê** e só escreve se o papel não estiver lá. Assim nenhuma chamada fica com efeito `duplicado` |
| 4 | **Os quatro sistemas em paralelo** | Fan-out `(apply_policy, (provision_email, provision_github, provision_chat, provision_cloud, approval_gate))` e `JoinNode` em [graph.py › build_workflow](access_pipeline/workflow/graph.py#L27) | O paralelismo é a forma do grafo, não uma decisão do modelo: o ADK agenda os ramos irmãos como tarefas concorrentes, e no `/admin/registro` as chamadas se sobrepõem |
| 5 | **Desligamento não deixa sobra** | [provisioning.py › revoke](access_pipeline/systems/provisioning.py#L63) com [engine.py › revocation_scope](access_pipeline/policy/engine.py#L122) (todos os times e canais da política, inclusive sensíveis). A nuvem remove todas as atribuições **do e-mail** da pessoa | O e-mail vem do diretório (MCP), não do texto. Cada remoção é filtrada pelo e-mail da pessoa, e por isso ninguém mais é afetado. A política de retentativa do desligamento é mais longa (`OFFBOARDING_RETRY_MAX_ATTEMPTS`) e "insiste até concluir" |

**Trilha de auditoria.** A trilha fica em [db.py › add_event](access_pipeline/store/db.py#L132) (SQLite, sobrevive a reinícios). O que é de negócio é gravado pelos nós: pedido extraído, perguntas e respostas do RH, decisão do gestor e conclusão. Cada tentativa HTTP é gravada pelo observador do transporte, em [runtime.py › build_runtime](access_pipeline/runtime.py#L57). As chamadas ao modelo vêm do [audit_plugin.py › AuditPlugin](access_pipeline/plugins/audit_plugin.py#L26). O pedido extraído é gravado pelo nó `validate_request`, porque a saída de um agente não chega ao plugin como saída de nó.

Mais detalhes e diagramas de sequência: [docs/garantias.md](docs/garantias.md).

## Como rodar

### Pré-requisitos

- Ubuntu 22.04, 24.04 ou 26.04 (amd64) ou macOS (Intel ou Apple Silicon). Detalhes em [REQUIREMENTS.md](REQUIREMENTS.md).
- **Python 3.12** e **uv** (o `make install` instala os dois via [mise](https://mise.jdx.dev), só no seu usuário).
- **Docker + Docker Compose** apenas para o caminho com `make up`. No macOS, use **Colima** no lugar do Docker Desktop.
- Uma chave do **Google AI Studio** (<https://aistudio.google.com/apikey>).

### Variáveis do `.env`

```bash
cp .env.example .env      # ou: make env
```

| Variável | Obrigatória | Padrão | Descrição |
|---|---|---|---|
| `GOOGLE_API_KEY` | **sim** | — | Chave do Google AI Studio |
| `EXTRACTOR_MODEL` | não | `gemini-2.5-flash` | Modelo Gemini do agente extrator |
| `API_PORT` | não | `8000` | Porta da API |
| `NIMBUS_SISTEMAS_URL` / `NIMBUS_DIRETORIO_URL` | não | `http://localhost:8100` / `http://localhost:8765/mcp` | Onde a API encontra a Nimbus |

As demais variáveis (retentativas, logs, portas da observabilidade) estão em [docs/configuracao.md](docs/configuracao.md). O `.env` **nunca** é versionado.

### Opção A: só com `uv` (sem Docker, sem make)

Em três terminais, a partir da raiz do repositório:

```bash
uv sync
uv run nimbus-sistemas     # terminal 1: sistemas simulados em http://localhost:8100
uv run nimbus-diretorio    # terminal 2: diretório MCP em http://localhost:8765/mcp
uv run access-pipeline-api # terminal 3: API em http://localhost:8000  (Swagger em /docs)
```

Para parar a API, use Ctrl+C. Os pedidos que esperam resposta continuam salvos em `var/`, e basta subir de novo com o mesmo comando.

### Opção B: com `make` e Docker Compose (stack completa com observabilidade)

```bash
make install            # mise + Python + uv + dependências (sem nada global)
make env                # cria o .env; preencha GOOGLE_API_KEY
make up                 # checa SO/dependências/portas, builda e sobe tudo
make test               # sobe a stack, roda unitários + integração e derruba
make down               # para a stack
```

| Serviço | URL |
|---|---|
| API + Swagger | <http://localhost:8000/docs> |
| Sistemas / diretório da Nimbus | <http://localhost:8100> · <http://localhost:8765/mcp> |
| Grafana (admin/admin) | <http://localhost:3000> |
| Prometheus · Jaeger | <http://localhost:9090> · <http://localhost:16686> |

`make help` lista todos os alvos. Também existem `make run-local` / `make stop-local`, que sobem tudo com `uv` em segundo plano.

### Testar rapidamente

```bash
curl -s -X POST localhost:8000/pedidos -H 'content-type: application/json' \
  -d '{"texto": "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03."}'
uv run nimbus-verificar --pessoa carla.mendes@nimbus.dev --time risco --cargo engenheiro-de-software --nivel pleno
```

Versão do projeto: veja o arquivo [VERSION](VERSION) (`make version` ou `uv run access-pipeline-api --version`).
