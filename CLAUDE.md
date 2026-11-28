# CLAUDE.md

<!-- TOC -->

- [CLAUDE.md](#claudemd)
  - [Fonte da verdade e escopo](#fonte-da-verdade-e-escopo)
  - [Guardrails (nunca quebrar)](#guardrails-nunca-quebrar)
  - [Versão do projeto](#versão-do-projeto)
  - [Documentação](#documentação)
    - [TOC obrigatório em todo `.md`](#toc-obrigatório-em-todo-md)
    - [Diagramas Mermaid com analogias](#diagramas-mermaid-com-analogias)
    - [Referências ao código](#referências-ao-código)
  - [Atualizar dependências (somente quando solicitado explicitamente)](#atualizar-dependências-somente-quando-solicitado-explicitamente)
  - [Checklist antes de concluir qualquer mudança](#checklist-antes-de-concluir-qualquer-mudança)
  - [Mapa rápido](#mapa-rápido)

<!-- TOC -->

Instruções e guardrails para manter este repositório atualizado e consistente com o [TASK.md](TASK.md) (fonte da verdade do desafio) e com o [PLAN.md](PLAN.md) (plano de implementação).

## Fonte da verdade e escopo

- O **TASK.md** define requisitos, contrato da API, fluxo do avaliador e critérios de aceite. Em caso de conflito, o TASK.md vence.
- Toda mudança de código precisa deixar README, `docs/`, diagramas e testes coerentes com o comportamento real.
- Filosofia: **o modelo lê o pedido, a política decide o acesso e o código garante que ele aconteça uma vez só.**

## Guardrails (nunca quebrar)

1. **Não alterar** `dados/`, `nimbus/` e `testes/`. **Não importar** `nimbus` em `access_pipeline/` (`make check-protected`).
2. O diretório é consultado **somente via MCP** ([mcp_client.py](access_pipeline/directory/mcp_client.py)), nunca lendo `dados/diretorio.json`.
3. A lista de acessos é calculada **em código** a partir de `dados/politica.json` ([engine.py](access_pipeline/policy/engine.py)). O modelo nunca escolhe, adiciona ou remove acesso.
4. Toda escrita nos sistemas deve ser **idempotente por construção** (nada de "criar e limpar depois"). Nenhuma chamada pode gerar efeito `duplicado`.
5. Os quatro sistemas são atendidos em **ramos paralelos** do grafo, com `JoinNode`.
6. Acessos sensíveis só entram após aprovação do gestor, e a pendência sobrevive ao reinício da API.
7. O **contrato da API** (caminhos, campos, status `201/200/404/409`) não muda ([docs/api.md](docs/api.md)).
8. **Nenhum segredo versionado**: `.env` no `.gitignore`, `.env.example` só com nomes (`make check-secrets`).
9. **Idiomas**: documentação em pt-BR, código e comentários em en-US.
10. **Versões exatas** de dependências, ferramentas e imagens. O ADK fica na série 2 e ≥ 2.2.0.
11. Erros sempre com **código `E-...`, mensagem e dica de causa raiz** ([errors.py](access_pipeline/errors.py)). Códigos novos entram em [docs/troubleshooting.md](docs/troubleshooting.md).
12. Portas configuráveis por variável de ambiente, documentadas em [docs/configuracao.md](docs/configuracao.md).

## Versão do projeto

- O arquivo [VERSION](VERSION) é a **fonte única** da versão (hoje `1.0.0`). Python ([version.py](access_pipeline/version.py)), Makefile, OpenAPI, `/health` e labels das imagens Docker leem dele.
- Para mudar a versão: `make bump-version NEW_VERSION=x.y.z` (atualiza `VERSION`, `pyproject.toml` e `uv.lock`). Depois rode `make check-version`.

## Documentação

### TOC obrigatório em todo `.md`

- Todo arquivo Markdown (exceto em `dados/`, `nimbus/`, `testes/`) tem um sumário logo após o título `#`, **entre duas tags idênticas `<!-- TOC -->`**. **Não usar `<!-- /TOC -->`**, que conflita com plugins de TOC.
- O sumário inclui o título `#` como primeiro item, igual ao plugin.
- Gere ou atualize com `make toc` ([scripts/toc.py](scripts/toc.py), idempotente: nunca duplica o bloco). Confira com `make check-toc`.
- Ao criar um `.md` novo, coloque o par de tags `<!-- TOC -->` vazio após o título e rode `make toc`.

### Diagramas Mermaid com analogias

- Ao mudar **arquitetura, fluxo da API, fluxo dos agentes, grafo do workflow, testes, classes ou modelo de dados**, crie ou atualize o diagrama Mermaid correspondente em `docs/` (ou no README).
- Todo diagrama vem acompanhado de uma **analogia** em linguagem simples, para iniciantes (bloco `> **Analogia:** ...`).
- Valide **sempre** com `make validate-mermaid`, que renderiza com a imagem Docker `minlag/mermaid-cli` e falha em diagrama inválido.

### Referências ao código

- Cite código no formato `[arquivo › símbolo](caminho/arquivo.py#Lnn)`. `make doc-refs` corrige as linhas automaticamente, e `make check-doc-refs` falha se um símbolo ou arquivo citado deixar de existir, ou se houver link quebrado.
- A seção **Garantias** do README precisa apontar arquivos e trechos que existem (critério de aceite).

## Atualizar dependências (somente quando solicitado explicitamente)

Faça isto **apenas** quando alguém pedir explicitamente para atualizar as versões dos softwares. Use sempre fontes oficiais (PyPI, GitHub Releases, Docker Hub e registries oficiais, documentação oficial) e prefira versões publicadas há pelo menos duas semanas.

1. **Python (pyproject/uv.lock):**
   - `google-adk`: consulte <https://pypi.org/project/google-adk/>. Mantenha a **série 2** e a versão **exata** (`google-adk==2.x.y`). Leia o changelog e confira as APIs usadas (Workflow, FunctionNode, JoinNode, RequestInput, App/ResumabilityConfig, SqliteSessionService, plugins).
   - Demais pacotes fixados com `==` no `pyproject.toml`: atualize cada um para a versão exata mais recente e rode `uv lock --upgrade` e `uv sync`.
2. **Ferramentas do mise** ([.mise.toml](.mise.toml)): `mise ls-remote python 3.12` e `mise ls-remote uv`. Atualize as versões exatas. A imagem base do Dockerfile (`python:3.12.x-slim-...`) e `UV_IMAGE` devem acompanhar o mesmo Python e uv.
3. **Imagens Docker** ([docker-compose.yml](docker-compose.yml), [docker/Dockerfile](docker/Dockerfile), [scripts/validate_mermaid.sh](scripts/validate_mermaid.sh)): Prometheus, Grafana, Loki, Alloy, Jaeger, mermaid-cli, Python e uv, sempre com tag exata. **Jaeger:** só passe da 2.20.0 se o datasource do Grafana suportar a API v3 (veja [docs/limitacoes-adk.md](docs/limitacoes-adk.md)).
4. **Sistemas operacionais suportados:** revise a lista em [scripts/check_os.sh](scripts/check_os.sh) (`SUPPORTED_UBUNTU`) e no Makefile/docs se surgir uma nova versão LTS do Ubuntu ou mudança no macOS.
5. **Arquivos de requirements** (atualize no mesmo PR):
   - [REQUIREMENTS.md](REQUIREMENTS.md) (genérico, redireciona por sistema operacional),
   - [docs/requirements/REQUIREMENTS-ubuntu.md](docs/requirements/REQUIREMENTS-ubuntu.md),
   - [docs/requirements/REQUIREMENTS-macos.md](docs/requirements/REQUIREMENTS-macos.md),
   - confira os comandos de instalação contra as páginas oficiais (Docker Engine para Ubuntu, Colima, Homebrew, mise e uv) e atualize as versões citadas.
6. Atualize as versões citadas em `docs/` (por exemplo, a tabela de imagens em [docs/docker.md](docs/docker.md)) e no README.
7. Valide tudo: `make verify-all`, `make validate-mermaid`, `make build-multiarch` e `make test`. Para a validação final, use o Gemini real.

## Checklist antes de concluir qualquer mudança

```bash
make format
make verify-all          # versão, protegidas, segredos, TOC, referências, lint
make validate-mermaid    # se houver diagramas novos/alterados
make test                # stack + unitários + integração (EXTRACTOR_MODEL=offline-rules para poupar cota)
```

## Mapa rápido

| Preciso mexer em... | Arquivo |
|---|---|
| Grafo do workflow | [access_pipeline/workflow/graph.py](access_pipeline/workflow/graph.py) |
| Nós (política, provisionamento, aprovação, revogação) | [access_pipeline/workflow/nodes.py](access_pipeline/workflow/nodes.py) |
| Agente e prompt | [access_pipeline/agents/](access_pipeline/agents/) |
| Idempotência por sistema | [access_pipeline/systems/](access_pipeline/systems/) |
| Contrato da API | [access_pipeline/api/](access_pipeline/api/) |
| Trilha e pedidos | [access_pipeline/store/db.py](access_pipeline/store/db.py) |
| Métricas | [access_pipeline/telemetry.py](access_pipeline/telemetry.py) e [plugins/](access_pipeline/plugins/) |
| Stack Docker e observabilidade | [docker-compose.yml](docker-compose.yml), [docker/](docker/) |
