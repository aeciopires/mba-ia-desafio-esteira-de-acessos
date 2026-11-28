# Plano de implementação: esteira de acessos da Nimbus

<!-- TOC -->

- [Plano de implementação: esteira de acessos da Nimbus](#plano-de-implementação-esteira-de-acessos-da-nimbus)
  - [1. Visão geral](#1-visão-geral)
  - [2. Premissas e restrições](#2-premissas-e-restrições)
  - [3. Decisões técnicas](#3-decisões-técnicas)
    - [3.1 Stack e versões](#31-stack-e-versões)
    - [3.2 Modelos Gemini](#32-modelos-gemini)
    - [3.3 Estrutura de diretórios](#33-estrutura-de-diretórios)
  - [4. Arquitetura](#4-arquitetura)
    - [4.1 Grafo do workflow](#41-grafo-do-workflow)
    - [4.2 Agente extrator e diretório MCP](#42-agente-extrator-e-diretório-mcp)
    - [4.3 Política em código](#43-política-em-código)
    - [4.4 Provisionamento idempotente por sistema](#44-provisionamento-idempotente-por-sistema)
    - [4.5 Paralelismo, junção e retentativa](#45-paralelismo-junção-e-retentativa)
    - [4.6 Aprovação do gestor e retomada após reinício](#46-aprovação-do-gestor-e-retomada-após-reinício)
    - [4.7 Desligamento](#47-desligamento)
    - [4.8 Persistência e trilha de auditoria](#48-persistência-e-trilha-de-auditoria)
    - [4.9 API e OpenAPI/Swagger](#49-api-e-openapiswagger)
    - [4.10 Tratamento de erros e mensagens de causa raiz](#410-tratamento-de-erros-e-mensagens-de-causa-raiz)
  - [5. Versionamento (VERSION)](#5-versionamento-version)
  - [6. Docker, Docker Compose e observabilidade](#6-docker-docker-compose-e-observabilidade)
    - [6.1 Imagens e plataformas suportadas](#61-imagens-e-plataformas-suportadas)
    - [6.2 Serviços do Compose](#62-serviços-do-compose)
    - [6.3 Rede dos serviços Nimbus dentro do Compose](#63-rede-dos-serviços-nimbus-dentro-do-compose)
    - [6.4 Métricas, traces e logs](#64-métricas-traces-e-logs)
  - [7. Makefile, mise e sistemas operacionais suportados](#7-makefile-mise-e-sistemas-operacionais-suportados)
  - [8. Variáveis de ambiente e portas](#8-variáveis-de-ambiente-e-portas)
  - [9. Testes](#9-testes)
  - [10. Documentação](#10-documentação)
    - [10.1 Arquivos](#101-arquivos)
    - [10.2 TOC idempotente](#102-toc-idempotente)
    - [10.3 Diagramas Mermaid e validação](#103-diagramas-mermaid-e-validação)
    - [10.4 CLAUDE.md](#104-claudemd)
  - [11. Fases de execução](#11-fases-de-execução)
  - [12. Matriz de rastreabilidade (critérios de aceite)](#12-matriz-de-rastreabilidade-critérios-de-aceite)
  - [13. Riscos e mitigações](#13-riscos-e-mitigações)
  - [14. Checklist final de revisão](#14-checklist-final-de-revisão)
  - [15. Status da implementação e desvios do plano](#15-status-da-implementação-e-desvios-do-plano)

<!-- TOC -->

## 1. Visão geral

Construir, com Google ADK 2.x, uma API em Python que recebe pedidos de admissão e desligamento em texto livre e os transforma exatamente nos acessos previstos em `dados/politica.json`, criados uma única vez, em paralelo nos quatro sistemas, com aprovação do gestor para o que é sensível e com trilha de auditoria persistente.

Princípio que guia todas as decisões:

> **O modelo lê o pedido, a política decide o acesso e o código garante que ele aconteça uma vez só.**

Analogia para iniciantes: a esteira é uma **linha de montagem**. O agente é o **recepcionista** que lê o bilhete do RH e preenche um formulário padronizado; a política é o **manual da fábrica** que diz quais peças cada pedido leva; os ramos paralelos são **quatro bancadas** trabalhando ao mesmo tempo; o gestor é o **supervisor** que precisa assinar as peças sensíveis; e a trilha de auditoria é a **caixa-preta** que registra tudo.

## 2. Premissas e restrições

- `dados/`, `nimbus/` e `testes/` **não são alterados**. Nenhum código da solução faz `import nimbus`. Uma verificação automatizada (`make check-protected`) compara essas pastas com o commit base `9acdff9` via `git diff --exit-code 9acdff9 -- dados nimbus testes` e um `grep` garante a ausência de `import nimbus`/`from nimbus` no pacote da solução.
- Os serviços da Nimbus têm `HOST = 127.0.0.1` e portas fixas (`8100` e `8765`) no próprio código. Como não podemos alterá-los, as portas configuráveis valem para a **nossa** API e para a observabilidade; para a Nimbus, as variáveis configuram apenas **os endereços que o nosso cliente usa** (`NIMBUS_SISTEMAS_URL`, `NIMBUS_DIRETORIO_URL`).
- O diretório é consultado **somente** pelo servidor MCP (`http://localhost:8765/mcp`), nunca lendo `dados/diretorio.json`.
- A política é lida de `dados/politica.json` pelo nosso próprio código (reimplementação do cálculo; sem importar `nimbus.estado.calcular_acessos`).
- Caminho oficial do avaliador: `uv sync` + `uv run nimbus-sistemas` + `uv run nimbus-diretorio` + comando da API documentado no README. Docker Compose e Makefile são **caminhos adicionais**, e o README mantém as instruções sem `make` (só com `uv`).
- Documentação em pt-BR; código, identificadores e comentários em en-US.
- Um pedido por vez (fora de escopo concorrência); reinício só durante espera humana.
- `.env` fora do Git; `.env.example` versionado com os nomes das variáveis e **sem valores** de segredo.

## 3. Decisões técnicas

### 3.1 Stack e versões

| Item | Escolha | Observação |
|---|---|---|
| Python | 3.12 (já em `.python-version`) | gerenciado por mise + uv |
| Gerenciador | uv | `pyproject.toml` existente recebe as dependências |
| Agentes/workflow | `google-adk==<2.x.y exata>` | ≥ 2.2.0, série 2, versão exata verificada no PyPI no momento da implementação |
| API | FastAPI + Uvicorn | já presentes no projeto |
| Cliente HTTP | httpx (async) | já presente |
| MCP | `mcp` (já presente) via `McpToolset`/cliente streamable HTTP | |
| Persistência | SQLite em `var/` (`DatabaseSessionService` do ADK + tabelas próprias) | `aiosqlite` / `sqlalchemy` conforme exigência do ADK |
| Configuração | `pydantic-settings` + `python-dotenv` | carrega `.env` |
| Retentativa | implementação própria (backoff exponencial com jitter) ou `tenacity` fixado | ver 4.5 |
| Observabilidade | OpenTelemetry SDK + exportador OTLP, `prometheus-client`, logs JSON | |
| Testes | pytest, pytest-asyncio, respx | grupo `dev` |
| Ferramentas | mise (python, uv), Docker + Docker Compose (do sistema operacional), Colima no macOS | |

Regra: **toda versão é exata** (dependências Python no `pyproject.toml`/`uv.lock`, ferramentas no `.mise.toml`, imagens Docker com tag exata). As versões são obtidas das fontes oficiais (PyPI, GitHub releases, Docker Hub/registries oficiais) na fase de implementação e nunca inventadas.

### 3.2 Modelos Gemini

- Modelo configurável por variável de ambiente: `EXTRACTOR_MODEL` (agente extrator). Opcional `EXTRACTOR_MODEL_DEV` documentado para separar cota de desenvolvimento e de validação, conforme a dica do enunciado.
- Fase 0 inclui um script `scripts/measure_models.py` que mede latência e acerto de extração (cargo/nível/gênero, "plena" → `pleno`, "sênior" → `senior`) nos pedidos do fluxo do avaliador, para escolher o modelo com base em dados.
- Mitigação para modelos menores: `output_schema` com enums dos ids válidos, `temperature=0`, validação em código e uma retentativa automática quando a resposta vier vazia ou inválida.
- Variável de chave: `GOOGLE_API_KEY` (e `GOOGLE_GENAI_USE_VERTEXAI=FALSE`).

### 3.3 Estrutura de diretórios

```
.
├── VERSION                      # 1.0.0 – fonte única de versão
├── .env.example                 # nomes das variáveis, sem valores
├── .mise.toml                   # python, uv (versões exatas)
├── Makefile
├── README.md                    # pt-BR, substitui o enunciado, aponta para docs/
├── CONTRIBUTING.md
├── REQUIREMENTS.md              # genérico, redireciona por S.O.
├── CLAUDE.md
├── PLAN.md
├── TASK.md
├── access_pipeline/             # código da solução (en-US)
│   ├── __init__.py              # __version__
│   ├── version.py               # lê VERSION / importlib.metadata
│   ├── config.py                # Settings (pydantic-settings)
│   ├── errors.py                # erros com código e dica de causa raiz
│   ├── logging_setup.py         # logs JSON com trace_id/span_id/request_id
│   ├── telemetry.py             # OpenTelemetry + Prometheus
│   ├── main.py                  # entrypoint `access-pipeline-api` (checagem de porta, preflight)
│   ├── api/                     # app.py, routes.py, schemas.py, service.py
│   ├── agents/                  # extractor.py, prompts.py, schemas.py
│   ├── workflow/                # graph.py + nodes/ (validate, policy, provision, approval, revoke, join, finalize)
│   ├── policy/                  # engine.py (cálculo), email.py (endereço)
│   ├── directory/               # mcp_client.py (consultas ao diretório)
│   ├── systems/                 # http.py (retry), email.py, github.py, chat.py, cloud.py
│   ├── store/                   # db.py, requests_repo.py, audit_repo.py
│   └── plugins/                 # audit_plugin.py, metrics_plugin.py
├── tests/
│   ├── unit/
│   └── integration/             # fluxo do avaliador, passos 1–12
├── scripts/
│   ├── toc.py                   # TOC idempotente
│   ├── check_os.sh              # S.O. suportado
│   ├── check_deps.sh            # dependências
│   ├── check_ports.sh           # portas livres
│   ├── validate_mermaid.sh      # valida diagramas com Docker
│   └── measure_models.py
├── docker/
│   ├── Dockerfile
│   ├── gateway/                 # socat para expor serviços Nimbus (ver 6.3)
│   └── observability/
│       ├── prometheus/prometheus.yml
│       ├── grafana/provisioning/{datasources,dashboards}/ + dashboards/*.json
│       ├── loki/loki-config.yaml
│       └── alloy/config.alloy
├── docker-compose.yml
├── docs/                        # documentação pt-BR (ver 10.1)
├── dados/  nimbus/  testes/     # intocados
└── var/                         # runtime (gitignored): sqlite, logs, diretorio-consultas.log
```

`pyproject.toml`: manter o projeto, ajustar `version = "1.0.0"`, incluir `access_pipeline` no build (`[tool.uv.build-backend] module-name = ["nimbus", "access_pipeline"]` – confirmar suporte na versão do uv; alternativa: trocar backend para hatchling), adicionar o script `access-pipeline-api = "access_pipeline.main:main"` e `testpaths = ["testes", "tests"]` com markers `unit` e `integration`.

## 4. Arquitetura

### 4.1 Grafo do workflow

```mermaid
flowchart TD
    A[receive_request<br/>código] --> B[extract_request<br/>LlmAgent + output_schema]
    B --> C[validate_with_directory<br/>código + MCP]
    C -- dado faltante/inválido --> Q[ask_hr<br/>RequestInput dado_faltante]
    Q -- resposta do RH --> B
    C -- válido --> R{route_by_type<br/>código}
    R -- admissao --> P[apply_policy<br/>código: politica.json]
    P --> F((fan-out))
    F --> E1[provision_email]
    F --> E2[provision_github]
    F --> E3[provision_chat]
    F --> E4[provision_cloud]
    F --> AP[request_approval<br/>RequestInput aprovacao]
    AP -- aprovado --> S[provision_sensitive<br/>github + nuvem em paralelo]
    AP -- recusado --> SK[skip_sensitive]
    E1 & E2 & E3 & E4 & S & SK --> J[join_admission]
    R -- desligamento --> D((fan-out))
    D --> D1[revoke_email]
    D --> D2[revoke_github]
    D --> D3[revoke_chat]
    D --> D4[revoke_cloud]
    D1 & D2 & D3 & D4 --> JD[join_offboarding]
    J --> Z[finalize<br/>situacao + acessos + trilha]
    JD --> Z
```

- O ramo `request_approval` só existe quando o perfil tem acesso sensível. Como um nó que espera humano **pausa só o próprio ramo**, os quatro ramos não sensíveis terminam antes de a API devolver `aguardando_resposta` (passo 5 do avaliador).
- Nenhum nó de provisionamento é alcançável antes de `validate_with_directory` aprovar tudo (passos 3 e 4: nada criado antes da resposta).
- Nomes exatos de classes do ADK 2.x (nós de função, `RequestInput`, arestas paralelas/junção, `App`, `ResumabilityConfig`) serão confirmados na **Fase 0** lendo a documentação oficial e o código-fonte instalado em `.venv`. Se alguma primitiva não existir ou se comportar diferente, a limitação e o contorno vão para `docs/limitacoes-adk.md` e para o README.

### 4.2 Agente extrator e diretório MCP

- **Um único `LlmAgent`** (`extractor`) com `output_schema` `ExtractedRequest`: `type` (`admissao`|`desligamento`|null), `person_name`, `team`, `role`, `level` (ids ou null), `missing_fields`.
- Antes da chamada ao modelo, um nó de código consulta o MCP (`listar_times`, `listar_cargos`) e injeta o catálogo no estado da sessão; a instrução manda escolher **somente** ids do catálogo e devolver `null` quando não houver correspondência (sem chute). Isso resolve "Jurídico" → `null` sem depender do modelo acertar.
- Na resposta ao RH, o agente recebe texto original + perguntas/respostas anteriores e reextrai; os campos já validados são preservados pelo código (o modelo não pode "desfazer" um campo válido).
- `validate_with_directory` (código) confere cada campo **via MCP**: `consultar_time`, `listar_cargos` (cargo e nível), e no desligamento `consultar_colaborador` (pessoa existe e está ativa). Falha → pendência `dado_faltante` com mensagem objetiva (ex.: "O time 'Jurídico' não existe no diretório. Qual é o time de Rodrigo Salles? Opções: Pagamentos, Risco, Plataforma, Dados").
- Cliente MCP próprio (`directory/mcp_client.py`) com timeout, retentativa e erro de causa raiz claro quando `localhost:8765/mcp` não responde. Cada consulta gera evento na trilha e aparece em `var/diretorio-consultas.log` (gravado pelo servidor MCP).
- Por que só um agente: menos chamadas ao modelo (cota), menos variabilidade; todo o resto é determinístico.

### 4.3 Política em código

- `policy/engine.py`: `compute_access(policy, team, level) -> AccessPlan` soma `todos` + `por_time[team]` + `por_nivel[level]`, remove repetidos mantendo ordem e separa `regular` × `sensitive` usando o bloco `sensiveis`.
- `policy/email.py`: primeiro nome + último sobrenome, minúsculas, sem acentos (`unicodedata.normalize("NFKD")`), separados por ponto, `@nimbus.dev`.
- `revocation_scope(policy)`: união de todos os `times_github`, `canais` e `papeis_nuvem` de todos os blocos (para o desligamento).
- O modelo nunca vê nem altera o `AccessPlan`; ele é calculado em nó de código a partir de `team`/`level` validados.

### 4.4 Provisionamento idempotente por sistema

Regra geral: toda escrita é segura para repetir **por construção**, nunca "cria e limpa depois".

| Sistema | Admissão | Sucesso quando | Desligamento |
|---|---|---|---|
| E-mail | `POST /email/contas` | `201` ou `409` (já existe) | `DELETE` → `204` ou `404` |
| GitHub | `PUT .../membros/{email}` (idempotente nativo) | `200` | `GET` membros de cada time da política; `DELETE` só onde é membro; `204` |
| Chat | `POST` com `Idempotency-Key` determinística `admission:{email}:{canal}` | `201` ou `200` (replay) | `DELETE` por canal da política onde a pessoa aparece; `204` |
| Nuvem | **ler antes de escrever**: `GET /nuvem/papeis?email=` e só faz `POST` se o papel não existe; após `503`/`504`/timeout, **relê** antes de tentar de novo | papel presente na leitura | `GET` atribuições da pessoa, `DELETE` por id; `404` após `504` = sucesso |

- Por que a nuvem funciona no passo 8: `grava_e_falha` aplica o efeito e responde `504`; a releitura (leituras não sofrem falhas) encontra o papel e não repete o `POST` → nenhum `duplicado`.
- Por que o chat funciona: `indisponivel` não aplica efeito; a mesma chave nas retentativas garante no máximo um registro.
- Papéis da nuvem do mesmo pedido são processados **em sequência dentro do ramo nuvem** (evita duas escritas concorrentes do mesmo papel); os ramos entre sistemas continuam paralelos.
- Antes do primeiro `POST` do chat, também se pode `GET` o canal para registrar `ja_existia` na trilha (opcional).

### 4.5 Paralelismo, junção e retentativa

- Fan-out nativo do grafo do ADK 2 (ramos irmãos) e nó de junção que só segue quando todos os ramos terminam. Se o ADK não oferecer a junção como esperado, contorno documentado: um nó de código que executa `asyncio.gather` dos quatro clientes (mantendo a sobreposição no `/admin/registro`), registrado em `docs/limitacoes-adk.md`.
- Dentro de cada ramo, os itens do mesmo sistema (ex.: canais `geral`, `avisos`, `risco`) podem rodar com `asyncio.gather` limitado, exceto a nuvem (ver 4.4).
- Retentativa (`systems/http.py`): repete em `503`, `504`, `429`, timeout e erro de conexão; backoff exponencial com jitter; parâmetros por variável (`RETRY_MAX_ATTEMPTS`, `RETRY_BASE_DELAY_S`, `RETRY_MAX_DELAY_S`). No desligamento usa `OFFBOARDING_RETRY_MAX_ATTEMPTS` maior ("insiste até concluir"). Erros `4xx` não esperados não são repetidos e geram erro com causa raiz.
- Timeout de leitura HTTP acima de 800 ms + margem (padrão 10 s, `SYSTEMS_HTTP_TIMEOUT_S`).
- Cada tentativa vira evento na trilha (`system_call`: sistema, operação, alvo, tentativa, status HTTP, resultado interpretado) e métrica.

### 4.6 Aprovação do gestor e retomada após reinício

- `request_approval` emite `RequestInput` com payload: `tipo: aprovacao`, `gestor {id, nome, email}` (obtido via MCP `consultar_time`), `acessos_sensiveis` (ex.: `github:infraestrutura`, `nuvem:deploy-producao`), mensagem.
- `pendencia.id` = id da chamada pendente do ADK (function call id do `RequestInput`), guardado na tabela `requests` junto com `invocation_id` e `session_id`.
- `App` com resumabilidade habilitada + `DatabaseSessionService` em SQLite (`var/sessions.db`). Após Ctrl+C e novo start, `POST /pedidos/{id}/respostas` reconstrói a `function_response` para a pausa pendente e chama `runner.run_async(..., invocation_id=...)` para retomar (mecanismo a confirmar na Fase 0 na doc oficial e no código-fonte do ADK).
- `409` quando `pendencia_id` não corresponde à pendência **aberta** do pedido (inclui responder duas vezes). Checagem feita antes de tocar no runner, dentro de uma transação SQLite (marca a pendência como respondida de forma atômica).
- Recusa: ramo segue para `skip_sensitive`; pedido conclui `concluido` sem erro e sem os sensíveis.

### 4.7 Desligamento

- Pessoa validada via MCP (`consultar_colaborador`); e-mail vem do diretório.
- Revoga em paralelo nos quatro sistemas usando `revocation_scope` (todos os times e canais da política, inclusive sensíveis) e a lista de atribuições da pessoa na nuvem.
- Só operações com o e-mail da pessoa; ids de nuvem filtrados por `email` → acesso de outra pessoa nunca é tocado (passo 9: Priscila intacta).
- Com sistema indisponível, retentativas até concluir (passo 10).

### 4.8 Persistência e trilha de auditoria

- SQLite `var/access_pipeline.db`:
  - `requests(pedido_id, session_id, invocation_id, situacao, pendencia_json, pedido_json, criados_json, revogados_json, created_at, updated_at)`.
  - `audit_events(id, pedido_id, ts, etapa, detalhe_json)` – append-only.
- Etapas: `pedido_recebido`, `pedido_extraido` (pedido estruturado), `consulta_diretorio`, `pergunta_rh`, `resposta_rh`, `politica_aplicada`, `aprovacao_solicitada`, `decisao_gestor`, `chamada_sistema`, `pedido_concluido`/`pedido_falhou`, `erro`.
- Fontes: nós de código gravam o que é de negócio (inclusive o pedido extraído, pois a saída do agente **não chega ao plugin como saída de nó**); o `AuditPlugin` (plugin do ADK) grava eventos de modelo/ferramenta/nó e erros. Ambos usam o mesmo repositório.
- `GET /pedidos/{id}/trilha` devolve lista ordenada `{horario, etapa, detalhe}`; sobrevive ao reinício por estar em disco.

### 4.9 API e OpenAPI/Swagger

| Rota | Sucesso | Erros |
|---|---|---|
| `POST /pedidos` `{"texto"}` | `201` + objeto pedido | `422` corpo inválido |
| `POST /pedidos/{id}/respostas` `{"pendencia_id","resposta"}` | `200` + objeto pedido | `404`, `409`, `422` |
| `GET /pedidos/{id}` | `200` | `404` |
| `GET /pedidos/{id}/trilha` | `200` lista | `404` |
| `GET /health`, `GET /ready` | status + versão + checagem dos dependentes | |
| `GET /metrics` | Prometheus | |
| `GET /docs`, `GET /redoc`, `GET /openapi.json` | Swagger UI/ReDoc/OpenAPI | |

- Objeto pedido sempre com os cinco campos: `pedido_id`, `situacao` (`aguardando_resposta`|`concluido`|`falhou`), `pendencia` (`null` ou `{id, tipo, mensagem, ...}`; na aprovação também `gestor` e `acessos_sensiveis`), `pedido`, `acessos {criados, revogados}` (itens como `"github:risco"`, `"nuvem:deploy-homolog"`).
- Swagger: modelos Pydantic com `examples` para cada pedido do fluxo do avaliador, respostas `404/409` documentadas, `version` do OpenAPI lida de `VERSION`, descrição com passo a passo para testar pelo navegador.
- A chamada é síncrona: devolve quando o pedido conclui ou pausa esperando humano.
- Entrypoint `uv run access-pipeline-api` (porta `API_PORT`, padrão `8000`).

### 4.10 Tratamento de erros e mensagens de causa raiz

- `errors.py`: hierarquia com **código estável**, mensagem e dica: ex. `E-NIMBUS-UNREACHABLE` ("Não foi possível conectar em http://localhost:8100. Causa provável: `uv run nimbus-sistemas` não está rodando. Verifique: `curl http://localhost:8100/admin/falhas`"), `E-MCP-UNREACHABLE`, `E-GEMINI-KEY-MISSING`, `E-GEMINI-QUOTA` (429/RESOURCE_EXHAUSTED → sugere trocar `EXTRACTOR_MODEL`), `E-PORT-IN-USE` (mostra o processo via `ss`/`lsof` e a variável para trocar a porta), `E-SYSTEM-RETRIES-EXHAUSTED` (sistema, operação, última resposta), `E-PENDING-MISMATCH`.
- Preflight no start da API: chave presente, porta livre, Nimbus e MCP alcançáveis (aviso, não bloqueio, para permitir subir em qualquer ordem), banco gravável.
- Logs JSON com `pedido_id`, `trace_id`, `span_id`, nó e código do erro; respostas `500` incluem `codigo` e `pedido_id` para correlação.
- Makefile e scripts: `set -euo pipefail`, mensagens `[ERRO] <causa> → <como corrigir>`, código de saída diferente de zero.

## 5. Versionamento (VERSION)

- Arquivo `VERSION` com `1.0.0` como fonte única.
- Python: `access_pipeline/version.py` lê `importlib.metadata.version(...)` com fallback para o arquivo `VERSION`; exposto em `__version__`, em `/health`, no OpenAPI, no log de inicialização e em `access-pipeline-api --version`.
- `pyproject.toml` com `version = "1.0.0"`; `make check-version` falha se divergir de `VERSION` (e `make bump-version VERSION=x.y.z` atualiza ambos).
- Makefile: `VERSION := $(shell cat VERSION)`; `make version` imprime; usado em tags e labels das imagens (`org.opencontainers.image.version`).

## 6. Docker, Docker Compose e observabilidade

### 6.1 Imagens e plataformas suportadas

- `docker/Dockerfile` multi-stage com base Python slim oficial (tag exata), `uv` copiado da imagem oficial do uv, `uv sync --frozen --no-dev`, usuário não-root, `HEALTHCHECK`.
- Uma imagem **multi-arquitetura** `linux/amd64` e `linux/arm64` via `docker buildx` (`make build` local para a arquitetura atual; `make build-multiarch` para as duas), tag `access-pipeline:$(VERSION)` e `:latest`.
- Plataformas suportadas e testadas: Ubuntu 22.04, 24.04 e 26.04 (amd64) com Docker Engine; macOS amd64 e arm64 com **Colima** (no lugar do Docker Desktop) + Docker CLI + Docker Compose.
- `make check-os` valida a combinação S.O./arquitetura antes de qualquer alvo que dependa de Docker.

### 6.2 Serviços do Compose

| Serviço | Função | Porta padrão (variável) |
|---|---|---|
| `nimbus-sistemas` | `uv run nimbus-sistemas` (config padrão) | 8100 (fixa) |
| `nimbus-diretorio` | `uv run nimbus-diretorio` | 8765 (fixa) |
| `nimbus-gateway` | socat expondo os serviços Nimbus (ver 6.3) | — |
| `api` | `uv run access-pipeline-api` | 8000 (`API_PORT`) |
| `prometheus` | métricas | 9090 (`PROMETHEUS_PORT`) |
| `grafana` | dashboards, traces, logs | 3000 (`GRAFANA_PORT`) |
| `jaeger` | UI de traces + OTLP | 16686 (`JAEGER_UI_PORT`), 4317/4318 (`OTLP_GRPC_PORT`/`OTLP_HTTP_PORT`) |
| `loki` | logs | 3100 (`LOKI_PORT`) |
| `alloy` | coleta logs dos containers e envia ao Loki | 12345 (`ALLOY_PORT`) |

- Volume bind `./var:/app/var` para que `var/diretorio-consultas.log` e o SQLite fiquem visíveis no host (passo 11) e persistam entre `make down`/`make up`.
- `healthcheck` em cada serviço e `depends_on: condition: service_healthy`.
- `.env` lido pelo Compose; a chave Gemini nunca entra na imagem.

### 6.3 Rede dos serviços Nimbus dentro do Compose

Os serviços Nimbus escutam em `127.0.0.1` (código não alterável), então portas publicadas pelo Docker não chegam neles diretamente. Solução:

- `nimbus-sistemas` é o **dono do namespace de rede**; `nimbus-diretorio`, `api` e `nimbus-gateway` usam `network_mode: "service:nimbus-sistemas"` e se enxergam como `localhost` (o MCP continua recebendo `Host: localhost`, compatível com a proteção de DNS rebinding do FastMCP).
- `nimbus-gateway` (imagem socat, tag exata) escuta no IP da interface do container nas portas 8100/8765 e encaminha para `127.0.0.1` — ligar no IP específico evita conflito com o bind em `127.0.0.1`.
- As portas 8100, 8765 e 8000 são publicadas no serviço dono do namespace, então `uv run nimbus-verificar` e o avaliador no host continuam usando `localhost`.
- Validar a abordagem no Ubuntu e no Colima na Fase 5; o contorno e o motivo ficam em `docs/limitacoes-adk.md`/`docs/docker.md`.

### 6.4 Métricas, traces e logs

- **Traces**: ADK já emite spans OpenTelemetry (agente, chamada ao modelo, ferramentas). Configurar `TracerProvider` com exportador OTLP para o Jaeger (`OTEL_EXPORTER_OTLP_ENDPOINT`), `service.name=access-pipeline`, `service.version=$(VERSION)`; instrumentar FastAPI e httpx (spans por chamada aos sistemas e ao MCP).
- **Métricas** (`/metrics`, `prometheus-client`):
  - ADK/LLM (via `MetricsPlugin` nos callbacks de modelo/ferramenta/agente): `adk_model_calls_total{model,status}`, `adk_model_latency_seconds`, `adk_tokens_total{model,kind}`, `adk_tool_calls_total{tool,status}`, `adk_agent_runs_total`.
  - Negócio: `pipeline_requests_total{type,status}`, `pipeline_pending{type}`, `pipeline_approvals_total{decision}`, `pipeline_access_changes_total{system,action,result}`, `pipeline_system_retries_total{system,reason}`, `pipeline_provision_duration_seconds{system}`, `pipeline_directory_queries_total{tool}`.
- **Logs**: JSON no stdout com `trace_id`/`span_id`; Alloy coleta via Docker e envia ao Loki com labels `service`, `level`.
- **Grafana** provisionado como código: datasources Prometheus, Jaeger e Loki; correlação Loki → Jaeger por `derivedFields` (`trace_id`), Jaeger → Loki por `tracesToLogs`, exemplars de métricas para traces quando disponível. Dashboards: "ADK / LLM", "Esteira de acessos – negócio", "Sistemas Nimbus – chamadas e retentativas".
- Sem Compose (só `uv`), a telemetria é opcional: `OTEL_ENABLED=false` por padrão no `.env.example`, `/metrics` sempre disponível.

## 7. Makefile, mise e sistemas operacionais suportados

`.mise.toml` gerencia **python** e **uv** (versões exatas). Docker, Docker Compose e Colima vêm do sistema operacional; o Makefile apenas checa e mostra as URLs oficiais de instalação.

Alvos principais (`make help` lista todos com descrição):

| Alvo | O que faz |
|---|---|
| `help` | lista alvos |
| `version` / `check-version` / `bump-version` | versão a partir de `VERSION` |
| `check-os` | aceita Ubuntu 22.04/24.04/26.04 x86_64 e macOS x86_64/arm64; caso contrário erro com a lista suportada |
| `check-dependencies` | checa mise, python, uv, docker, docker compose, (macOS) colima e se o daemon responde; imprime URL oficial do que faltar |
| `install` | instala o mise no diretório do usuário (instalador oficial, sem `sudo`), `mise install`, `uv sync`; não instala nada globalmente |
| `check-ports` | verifica as portas configuradas; erro indica processo e variável para trocar |
| `env` | cria `.env` a partir de `.env.example` se não existir |
| `build` / `build-multiarch` | imagens com tag `$(VERSION)` |
| `up` / `down` / `restart` / `logs` / `ps` | Compose (`up` roda `check-os`, `check-dependencies`, `check-ports`, espera healthchecks) |
| `run-local` | sobe Nimbus + API só com `uv` (sem Docker), em background com logs em `var/` |
| `reset` | `POST /admin/reset` |
| `test-unit` | `make up` → pytest `tests/unit` → `make down`, sempre exibindo o resultado (o `down` roda mesmo em falha) |
| `test-integration` | `make up` → pytest `tests/integration` → `make down` |
| `test` | `make up` → unitários + integração → `make down` |
| `lint` / `format` | ruff |
| `toc` / `check-toc` | TOC idempotente em todos os `.md` |
| `validate-mermaid` | valida diagramas com Docker |
| `check-protected` | `dados/`, `nimbus/`, `testes/` idênticos ao base e nenhum `import nimbus` |
| `check-secrets` | garante `.env` fora do Git e `.env.example` sem valores |
| `verify-all` | encadeia as checagens da entrega |

Os alvos de teste usam um padrão `trap`/`; status=$$?; $(MAKE) down; exit $$status` para garantir o `down` e propagar o código de saída.

## 8. Variáveis de ambiente e portas

`.env.example` (somente nomes; valores padrão documentados em `docs/configuracao.md` e aplicados no `config.py`/Compose):

```
GOOGLE_API_KEY=
GOOGLE_GENAI_USE_VERTEXAI=
EXTRACTOR_MODEL=
API_HOST=
API_PORT=
NIMBUS_SISTEMAS_URL=
NIMBUS_DIRETORIO_URL=
DATA_DIR=
DB_PATH=
LOG_LEVEL=
LOG_FORMAT=
RETRY_MAX_ATTEMPTS=
OFFBOARDING_RETRY_MAX_ATTEMPTS=
RETRY_BASE_DELAY_S=
RETRY_MAX_DELAY_S=
SYSTEMS_HTTP_TIMEOUT_S=
OTEL_ENABLED=
OTEL_EXPORTER_OTLP_ENDPOINT=
OTEL_SERVICE_NAME=
PROMETHEUS_PORT=
GRAFANA_PORT=
GRAFANA_ADMIN_USER=
GRAFANA_ADMIN_PASSWORD=
JAEGER_UI_PORT=
OTLP_GRPC_PORT=
OTLP_HTTP_PORT=
LOKI_PORT=
ALLOY_PORT=
```

- Se `API_PORT` estiver ocupada, a API sai com `E-PORT-IN-USE`, indicando o processo e a variável. `make check-ports` faz o mesmo antes de subir.
- Portas 8100/8765 da Nimbus são fixas no código protegido; a documentação explica isso e como liberar a porta se houver conflito.

## 9. Testes

**Unitários** (`tests/unit`, sem rede, rápidos):

- política: soma dos blocos, deduplicação, separação de sensíveis, escopo de revogação, perfis Carla/Rodrigo/Beatriz/Renata.
- e-mail: acentos, nomes compostos ("Priscila Alencar", "João da Silva Souza" → `joao.souza@nimbus.dev`).
- clientes dos sistemas com `respx`: 201/409 e-mail; chat reaproveita a mesma `Idempotency-Key`; nuvem relê após 504 e não repete `POST`; retentativa em 503; desistência após `RETRY_MAX_ATTEMPTS`; desligamento só toca o e-mail alvo.
- validação do diretório com MCP simulado (time inexistente gera pendência).
- API com runner simulado: contrato (5 campos, 201/200/404/409), `409` em resposta repetida.
- repositório de trilha e pedidos (persistência entre instâncias).
- `scripts/toc.py`: idempotência (rodar duas vezes = mesmo arquivo), marcadores `<!-- TOC -->`, inclusão do `#`, âncoras com acento.
- versão: `VERSION` ↔ `pyproject.toml` ↔ `__version__`.

**Integração** (`tests/integration`, marker `integration`, exige stack no ar e `GOOGLE_API_KEY`): um teste por passo do fluxo do avaliador (1–12), na ordem, usando `httpx` contra a API, `/admin/*` dos sistemas e `uv run nimbus-verificar` via `subprocess` com checagem do código 0. Inclui: sobreposição de intervalos no `/admin/registro` (passo 2), zero `duplicado` (passo 8), Priscila intacta (passo 9), reinício da API (passo 7: `docker compose restart api` ou reinício do processo local) e trilha do Tiago (passo 11).

Os testes do pacote base em `testes/` continuam rodando e não são alterados.

## 10. Documentação

### 10.1 Arquivos

- `README.md` (pt-BR, substitui o enunciado) com as seções obrigatórias **Arquitetura**, **Garantias** (para cada uma das cinco: arquivo, trecho/função e por que não depende do modelo) e **Como rodar** (pré-requisitos, variáveis do `.env`, comandos com `uv` e com `make`), e links para `docs/`.
- `docs/`:
  - `arquitetura.md` – visão geral, grafo, nós e agentes com o motivo de cada escolha.
  - `garantias.md` – detalhamento das cinco garantias com referências de código.
  - `api.md` – contrato, exemplos `curl`, Swagger.
  - `fluxo-agentes.md` – extração, perguntas ao RH, aprovação.
  - `observabilidade.md` – Prometheus, Grafana, Jaeger, Loki, correlação.
  - `docker.md` – Compose, rede, imagens, Colima.
  - `configuracao.md` – variáveis e portas.
  - `testes.md` – como rodar unitários e integração.
  - `troubleshooting.md` – códigos de erro e como resolver.
  - `limitacoes-adk.md` – limitações do framework e contornos.
  - `glossario.md` – termos com analogias para iniciantes.
  - `requirements/REQUIREMENTS-ubuntu.md` e `requirements/REQUIREMENTS-macos.md`.
- `REQUIREMENTS.md` genérico na raiz: explica como detectar o S.O. (`make check-os`) e redireciona para o arquivo específico. Cada arquivo específico traz: (1) caminho automático (`make check-os`, `make check-dependencies`, `make install`); (2) instalação manual com instruções **oficiais** (Docker Engine para Ubuntu, Colima + Docker CLI + Compose via Homebrew no macOS, mise, uv) com links para as páginas oficiais.
- `CONTRIBUTING.md`: fluxo de branch/PR, convenções (docs pt-BR, código en-US), `make lint test`, `make toc`, `make validate-mermaid`, regras das pastas protegidas e de segredos.

### 10.2 TOC idempotente

`scripts/toc.py` (`make toc`, `make check-toc`):

- Envolve o sumário entre **duas tags `<!-- TOC -->`** (abertura e fechamento iguais, compatível com plugins de Markdown; não usa `<!-- /TOC -->`).
- Se o bloco já existe, substitui só o conteúdo entre as tags; se não existe, insere logo após o título `#`. Rodar N vezes produz o mesmo arquivo (idempotente; nunca duplica o TOC).
- Lista o título `#` como primeiro item e os demais níveis indentados (igual ao plugin, como no `TASK.md`).
- Âncoras no padrão GitHub: minúsculas, mantém acentos, remove pontuação, espaço → `-`, sufixo `-1`, `-2` para títulos repetidos; ignora títulos dentro de blocos de código.
- `check-toc` falha se algum `.md` estiver desatualizado (usado em `verify-all`).
- Escopo: todos os `.md` do repositório exceto pastas protegidas e `.venv/`.

### 10.3 Diagramas Mermaid e validação

Diagramas (com analogia em texto ao lado de cada um):

- Arquitetura de componentes (API, workflow, agente, MCP, sistemas, SQLite, observabilidade) – "a fábrica".
- Grafo do workflow (seção 4.1) – "a linha de montagem".
- Sequência da admissão com aprovação e reinício – "o supervisor que assina depois".
- Sequência da resposta a `dado_faltante` – "o recepcionista que liga para o RH".
- Sequência de retentativa idempotente na nuvem (`504` → releitura) – "conferir o estoque antes de pedir de novo".
- Máquina de estados do pedido (`aguardando_resposta` → `concluido`/`falhou`).
- Diagrama de classes (Settings, AccessPlan, ExtractedRequest, clientes dos sistemas, repositórios, plugins).
- Diagrama ER do SQLite (`requests`, `audit_events`).
- Topologia do Docker Compose e fluxo de telemetria (métricas, traces, logs).
- Pirâmide/fluxo dos testes (unitários × integração, `make up`/`down`).

Validação: `scripts/validate_mermaid.sh` extrai cada bloco ` ```mermaid ` dos `.md` e renderiza com a imagem oficial do mermaid-cli (`ghcr.io/mermaid-js/mermaid-cli/mermaid-cli:<tag exata>`) via `docker run --rm`; falha apontando arquivo e linha do bloco inválido. Alvo `make validate-mermaid`.

### 10.4 CLAUDE.md

Conteúdo previsto:

- Fonte da verdade: `TASK.md`; ao mudar código, manter README, `docs/`, diagramas e `PLAN.md` consistentes.
- Guardrails: não alterar `dados/`, `nimbus/`, `testes/`; não importar `nimbus`; diretório só via MCP; política só em código; nunca versionar segredos; respeitar o contrato da API; docs pt-BR, código en-US; versões exatas.
- TOC obrigatório em todo `.md` entre duas tags `<!-- TOC -->`, gerado por `make toc`.
- Diagramas Mermaid com analogias para iniciantes: criar/atualizar quando a arquitetura, o fluxo, os testes ou as classes mudarem; validar com `make validate-mermaid`.
- Versão: `VERSION` é a fonte única; como fazer bump.
- **Somente quando solicitado explicitamente**: procedimento para atualizar dependências para as versões mais recentes (ADK e demais pacotes Python via `uv lock --upgrade` com fixação exata, ferramentas do `.mise.toml`, tags de imagens Docker, versões suportadas de Ubuntu/macOS), consultando fontes oficiais, rodando `make verify-all` e `make test`, e atualizando `REQUIREMENTS*.md`, `docs/` e `CONTRIBUTING.md` no mesmo PR.
- Checklist antes de concluir uma mudança (`make lint check-toc validate-mermaid check-protected check-secrets test`).

## 11. Fases de execução

| Fase | Entregas | Pronto quando |
|---|---|---|
| **0. Pesquisa e base** | `VERSION`, ADK fixado no `pyproject.toml`, `.mise.toml`, `.env.example`, `.gitignore` atualizado; spike no ADK 2.x confirmando: nós de função, `RequestInput`, fan-out/junção, `App` + resumabilidade, retomada via API, `DatabaseSessionService`, plugins, `output_schema`; medição dos modelos | spike documentado em `docs/limitacoes-adk.md`; `uv sync` ok |
| **1. Núcleo determinístico** | `policy/`, `config.py`, `errors.py`, `version.py`, `logging_setup.py`, `systems/` com retentativa e idempotência, `directory/mcp_client.py`, testes unitários | unitários verdes; provisionamento manual da Carla sem duplicados |
| **2. Agente e workflow** | `agents/extractor.py`, `workflow/` (grafo completo), `store/`, `plugins/audit_plugin.py` | admissão completa, dado faltante e desligamento rodando via script |
| **3. API** | `api/` com contrato, Swagger, `/health`, `/metrics`, `main.py` com preflight e checagem de porta | passos 2–7 manualmente, inclusive reinício |
| **4. Robustez** | cenários de falha (passos 8 e 10), métricas de negócio, mensagens de causa raiz | zero `duplicado` no registro; verificadores com código 0 |
| **5. Docker e observabilidade** | Dockerfile multi-arch, Compose com gateway, Prometheus, Grafana (dashboards, Jaeger, Loki), Jaeger, Loki, Alloy | `make up` sobe tudo saudável; traces/logs/métricas correlacionados no Grafana |
| **6. Makefile e S.O.** | todos os alvos da seção 7, scripts `check_*.sh` | `make check-os check-dependencies install up test down` em Ubuntu e macOS (Colima) |
| **7. Testes de integração** | `tests/integration` cobrindo passos 1–12 | `make test-integration` verde |
| **8. Documentação** | README, `docs/`, `REQUIREMENTS*.md`, `CONTRIBUTING.md`, `CLAUDE.md`, diagramas, `scripts/toc.py` | `make check-toc validate-mermaid` verdes; links e trechos citados existem |
| **9. Revisão final** | rodar o fluxo do avaliador do zero em clone limpo (com `uv` e com `make`), checklist da seção 14 | todos os critérios de aceite marcados |

## 12. Matriz de rastreabilidade (critérios de aceite)

| Critério | Onde é garantido | Como é verificado |
|---|---|---|
| ADK fixado (série 2, ≥ 2.2.0) | `pyproject.toml`, `uv.lock` | `make check-dependencies`, passo 12 |
| API em `localhost:8000` pelos comandos do README | `access_pipeline/main.py`, README | passo 1 |
| Pastas protegidas intactas / sem `import nimbus` | processo + `make check-protected` | passo 12 |
| Sem segredos versionados | `.gitignore`, `.env.example`, `make check-secrets` | passo 12 |
| Pedido completo conclui sem pendência | `agents/extractor.py`, `workflow/nodes/validate.py` | passo 2 |
| Sem time → `dado_faltante`, nada criado | `workflow/graph.py` (ordem das arestas), `validate.py` | passos 3 e 4 |
| Time inexistente → nova pergunta | `validate.py` + MCP `consultar_time` | passo 4 |
| Consultas no `var/diretorio-consultas.log` / só via MCP | `directory/mcp_client.py` | passo 11/12 |
| Garantia 1 (política) | `policy/engine.py`, nó `apply_policy` | verificador nos passos 2, 4, 7, 8 |
| Garantia 2 (gestor) | `workflow/nodes/approval.py`, `api/service.py` (resume, 409) | passos 5, 6, 7 |
| Garantia 3 (uma vez só) | `systems/*.py`, `systems/http.py` | passo 8 |
| Garantia 4 (paralelo) | fan-out/junção em `workflow/graph.py` | passo 2 (`/admin/registro`) |
| Garantia 5 (desligamento) | `workflow/nodes/revoke.py`, `policy/engine.py::revocation_scope` | passos 9 e 10 |
| Trilha completa e persistente | `store/audit_repo.py`, `plugins/audit_plugin.py`, nós | passos 7 e 11 |
| Contrato da API | `api/schemas.py`, `api/routes.py` | passos 2–11, testes de integração |
| README com Arquitetura, Garantias, Como rodar | `README.md` | passo 12 |

## 13. Riscos e mitigações

| Risco | Mitigação |
|---|---|
| Cota/latência do Gemini acabar durante a validação | um só agente, catálogo injetado, modelos distintos para dev/validação, métricas de tokens, erro `E-GEMINI-QUOTA` claro |
| Modelo trocar cargo/nível ou devolver vazio | enums no `output_schema`, `temperature=0`, validação via MCP em código, retentativa única em resposta vazia |
| API do ADK 2.x diferente do esperado (junção, retomada fora do `adk web`) | Fase 0 com spike lendo doc oficial e código-fonte; contornos documentados no README e em `docs/limitacoes-adk.md` |
| Duplicado na nuvem por concorrência | papéis da nuvem em sequência e releitura antes de cada `POST` |
| Pendência perdida no reinício | sessão ADK em SQLite + tabela `requests`; teste de integração do passo 7 |
| Serviços Nimbus presos em `127.0.0.1` dentro do Docker | namespace de rede compartilhado + gateway socat (6.3); caminho `uv` como principal |
| Portas ocupadas | variáveis de porta + `make check-ports` + `E-PORT-IN-USE` |
| Ubuntu 26.04/Colima com versões novas | matriz testada na Fase 6; `REQUIREMENTS-*.md` com links oficiais |

## 14. Checklist final de revisão

- [ ] Clone limpo → `.env` → `uv sync` → serviços Nimbus → API: passos 1–12 do avaliador manualmente.
- [ ] O mesmo com `make install && make up` e `make test`.
- [ ] `nimbus-verificar` com código 0 para Carla, Rodrigo, Beatriz (`--sem-sensiveis`), Tiago, Renata, Marcos e Priscila (`--desligado`).
- [ ] `GET /admin/registro`: sobreposição entre sistemas no passo 2; nenhum `duplicado` em toda a execução.
- [ ] Reinício da API durante a aprovação do Tiago e `409` na resposta repetida.
- [ ] Trilha do Tiago com pedido estruturado, decisão do gestor e chamadas com resultado.
- [ ] `make check-protected check-secrets check-version check-toc validate-mermaid lint`.
- [ ] README com Arquitetura, Garantias (arquivos e trechos existentes) e Como rodar; `docs/`, `REQUIREMENTS*.md`, `CONTRIBUTING.md` e `CLAUDE.md` revisados e com TOC.
- [ ] Swagger em `/docs` executando os quatro endpoints.
- [ ] Grafana com dashboards ADK e negócio, traces no Jaeger e logs no Loki correlacionados.
- [ ] Tudo na branch `main` do fork público.

## 15. Status da implementação e desvios do plano

Fases 0 a 9 implementadas. Em 28/11/2026, a validação ponta a ponta com o Gemini real (`make test`, Docker) passou: 68 testes unitários e os 12 passos de integração com `gemini-3.5-flash-lite`. Com `gemini-2.5-flash`, o padrão, os 7 casos de `scripts/measure_models.py` também acertaram.

Bug encontrado com o Gemini real e corrigido: um 429 **por minuto** (5 req/min no plano gratuito) fazia o nó do extrator tentar de novo e concluir o pedido, mas a API marcava o pedido como `falhou` com o código cru `E-ADK-RESOURCE_EXHAUSTED`. Agora o desfecho final do workflow (concluído ou pausado) decide a situação. Um erro de evento recuperado vira só um aviso no log, e um erro não recuperado sai com `E-GEMINI-QUOTA`/`E-GEMINI-ERROR`/`E-WORKFLOW-ERROR`, com dica. `EXTRACTOR_MAX_ATTEMPTS` passou de 3 para 5, com espera de até 30 s. Testes de regressão: `test_transient_model_error_recovered_by_retry_does_not_fail_request` e `test_model_error_without_recovery_fails_with_code_and_hint`.

| Item do plano | Decisão final | Motivo |
|---|---|---|
| `google-adk==<2.x.y>` | `google-adk==2.14.1` | Versão estável da série 2 publicada há mais de duas semanas (a 2.15.1 tinha dois dias) |
| `DatabaseSessionService` | `SqliteSessionService` | O primeiro exige o extra `google-adk[db]` (SQLAlchemy assíncrono); o segundo usa só `aiosqlite` |
| Gateway com imagem socat | [docker/gateway/forward.py](docker/gateway/forward.py) (Python, mesma imagem da API) | A imagem `alpine/socat` não é atualizada desde 2019 |
| Jaeger "tag exata mais recente" | `jaegertracing/jaeger:2.20.0` | A partir da 2.21, o Jaeger removeu `/api/services`, que o datasource do Grafana usa ([docs/limitacoes-adk.md](docs/limitacoes-adk.md)) |
| Validação no diretório | Catálogo injetado na instrução do agente + conferência em código via MCP | Um agente sem ferramentas: menos chamadas e menos variação |
| Testes sem chave | Modelo determinístico `EXTRACTOR_MODEL=offline-rules` (só testes) | Permite rodar unitários e integração completos sem gastar cota |
| Referências a código na doc | [scripts/doc_refs.py](scripts/doc_refs.py) (`make doc-refs` / `make check-doc-refs`) | Mantém a seção Garantias apontando trechos que existem |
