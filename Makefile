# Esteira de acessos da Nimbus - automação de desenvolvimento, testes e execução.
# Rode `make help` para ver todos os alvos. Tudo também pode ser feito sem make (veja README.md).

SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help
MAKEFLAGS += --no-print-directory

# --- configuration ------------------------------------------------------------------------
# Value of a variable: command line/environment first, then .env, then the default.
# (.env is not `include`d: its empty entries would override values exported in the shell.)
dotenv = $(or $($(1)),$(shell grep -E '^$(1)=.' .env 2>/dev/null | tail -1 | cut -d= -f2-),$(2))

VERSION        := $(shell cat VERSION 2>/dev/null || echo 0.0.0)
IMAGE          := nimbus-access-pipeline
PLATFORMS      ?= linux/amd64,linux/arm64
COMPOSE        := docker compose
MISE           := $(shell command -v mise 2>/dev/null || echo $(HOME)/.local/bin/mise)
RUN            := $(MISE) exec -- uv run
UID            := $(shell id -u)
GID            := $(shell id -g)

API_PORT                := $(call dotenv,API_PORT,8000)
NIMBUS_SISTEMAS_PORT    := $(call dotenv,NIMBUS_SISTEMAS_PORT,8100)
NIMBUS_DIRETORIO_PORT   := $(call dotenv,NIMBUS_DIRETORIO_PORT,8765)
PROMETHEUS_PORT         := $(call dotenv,PROMETHEUS_PORT,9090)
GRAFANA_PORT            := $(call dotenv,GRAFANA_PORT,3000)
JAEGER_UI_PORT          := $(call dotenv,JAEGER_UI_PORT,16686)
OTLP_GRPC_PORT          := $(call dotenv,OTLP_GRPC_PORT,4317)
OTLP_HTTP_PORT          := $(call dotenv,OTLP_HTTP_PORT,4318)
LOKI_PORT               := $(call dotenv,LOKI_PORT,3100)
ALLOY_PORT              := $(call dotenv,ALLOY_PORT,12345)

STACK_PORTS := API_PORT=$(API_PORT) NIMBUS_SISTEMAS_PORT=$(NIMBUS_SISTEMAS_PORT) NIMBUS_DIRETORIO_PORT=$(NIMBUS_DIRETORIO_PORT) \
	PROMETHEUS_PORT=$(PROMETHEUS_PORT) GRAFANA_PORT=$(GRAFANA_PORT) JAEGER_UI_PORT=$(JAEGER_UI_PORT) \
	OTLP_GRPC_PORT=$(OTLP_GRPC_PORT) OTLP_HTTP_PORT=$(OTLP_HTTP_PORT) LOKI_PORT=$(LOKI_PORT) ALLOY_PORT=$(ALLOY_PORT)

export VERSION UID GID API_PORT NIMBUS_SISTEMAS_PORT NIMBUS_DIRETORIO_PORT PROMETHEUS_PORT GRAFANA_PORT \
	JAEGER_UI_PORT OTLP_GRPC_PORT OTLP_HTTP_PORT LOKI_PORT ALLOY_PORT

BASE_COMMIT := 9acdff9
PROTECTED   := dados nimbus testes

# --- help ---------------------------------------------------------------------------------
.PHONY: help
help: ## Lista os alvos disponíveis
	@echo "Esteira de acessos da Nimbus $(VERSION)"
	@echo
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

# --- version ------------------------------------------------------------------------------
.PHONY: version check-version bump-version
version: ## Mostra a versão do projeto (arquivo VERSION)
	@echo $(VERSION)

check-version: ## Confere se VERSION e pyproject.toml têm a mesma versão
	@py=$$(grep -m1 -E '^version = ' pyproject.toml | cut -d'"' -f2); \
	if [[ "$$py" != "$(VERSION)" ]]; then \
	  echo "[ERRO] VERSION ($(VERSION)) difere de pyproject.toml ($$py). Rode: make bump-version NEW_VERSION=$(VERSION)" >&2; exit 1; \
	fi; echo "[OK] versão $(VERSION)"

bump-version: ## Atualiza VERSION e pyproject.toml (uso: make bump-version NEW_VERSION=x.y.z)
	@[[ "$(NEW_VERSION)" =~ ^[0-9]+\.[0-9]+\.[0-9]+$$ ]] || { echo "[ERRO] informe NEW_VERSION=x.y.z" >&2; exit 1; }
	@echo "$(NEW_VERSION)" > VERSION
	@sed -i.bak -E 's/^version = ".*"/version = "$(NEW_VERSION)"/' pyproject.toml && rm -f pyproject.toml.bak
	@$(MISE) exec -- uv lock >/dev/null
	@echo "[OK] versão atualizada para $(NEW_VERSION)"

# --- environment ----------------------------------------------------------------------------
.PHONY: check-os check-dependencies check-ports install env
check-os: ## Confere se o sistema operacional é suportado
	@bash scripts/check_os.sh

check-dependencies: check-os ## Confere as dependências e mostra a URL oficial do que faltar
	@bash scripts/check_deps.sh

check-ports: ## Confere se as portas da stack estão livres
	@if [[ -n "$$($(COMPOSE) ps -q 2>/dev/null)" ]]; then \
	  echo "[OK] stack já está no ar: portas em uso pela própria stack"; \
	else bash scripts/check_ports.sh $(STACK_PORTS); fi

install: check-os ## Instala o mise (no seu usuário), o Python/uv do projeto e as dependências
	@if [[ ! -x "$(MISE)" ]]; then \
	  echo "Instalando o mise em ~/.local/bin (instalador oficial https://mise.run)..."; \
	  curl -fsSL https://mise.run | sh || { echo "[ERRO] falha ao instalar o mise. Veja https://mise.jdx.dev/getting-started.html" >&2; exit 1; }; \
	fi
	@$(MISE) trust --quiet . || true
	@$(MISE) install || { echo "[ERRO] mise install falhou. Confira .mise.toml e sua conexão." >&2; exit 1; }
	@$(MISE) exec -- uv sync || { echo "[ERRO] uv sync falhou. Veja a mensagem acima." >&2; exit 1; }
	@$(MAKE) env
	@echo "[OK] Instalação concluída. Docker e Docker Compose vêm do sistema: veja REQUIREMENTS.md"

env: ## Cria o .env a partir do .env.example (se ainda não existir)
	@if [[ -f .env ]]; then echo "[OK] .env já existe"; else cp .env.example .env && echo "[OK] .env criado: preencha GOOGLE_API_KEY"; fi

# --- docker ---------------------------------------------------------------------------------
.PHONY: build build-multiarch up down restart logs ps reset clean
build: ## Constrói a imagem Docker local (tag = VERSION)
	@$(COMPOSE) build || { echo "[ERRO] build da imagem falhou. O daemon do Docker está no ar? (make check-dependencies)" >&2; exit 1; }
	@docker tag $(IMAGE):$(VERSION) $(IMAGE):latest
	@echo "[OK] imagem $(IMAGE):$(VERSION)"

build-multiarch: ## Constrói a imagem para linux/amd64 e linux/arm64 (PUSH=1 IMAGE_REPO=... para publicar)
	@docker buildx version >/dev/null 2>&1 || { echo "[ERRO] docker buildx não encontrado. Veja https://docs.docker.com/build/install-buildx/" >&2; exit 1; }
	@docker buildx inspect nimbus-builder >/dev/null 2>&1 || docker buildx create --name nimbus-builder --driver docker-container >/dev/null
	@docker buildx build --builder nimbus-builder --platform $(PLATFORMS) -f docker/Dockerfile \
	  --build-arg VERSION=$(VERSION) \
	  -t $(or $(IMAGE_REPO),$(IMAGE)):$(VERSION) \
	  $(if $(filter 1,$(PUSH)),--push,) .
	@echo "[OK] imagem multi-arquitetura $(PLATFORMS) construída$(if $(filter 1,$(PUSH)), e publicada,)"

up: check-dependencies env check-ports build ## Sobe a stack completa (Nimbus, API e observabilidade)
	@mkdir -p var
	@$(COMPOSE) up -d --wait || { echo "[ERRO] a stack não ficou saudável. Veja: make ps && make logs" >&2; $(COMPOSE) ps >&2; exit 1; }
	@echo
	@echo "[OK] Stack no ar:"
	@echo "  API (Swagger)   http://localhost:$(API_PORT)/docs"
	@echo "  Sistemas Nimbus http://localhost:$(NIMBUS_SISTEMAS_PORT)  | Diretório MCP http://localhost:$(NIMBUS_DIRETORIO_PORT)/mcp"
	@echo "  Grafana         http://localhost:$(GRAFANA_PORT)  (admin/admin)"
	@echo "  Prometheus      http://localhost:$(PROMETHEUS_PORT)  | Jaeger http://localhost:$(JAEGER_UI_PORT)"

down: ## Para a stack (mantém dados em var/ e volumes)
	@$(COMPOSE) down
	@echo "[OK] stack parada"

restart: ## Reinicia só a API (os pedidos pendentes sobrevivem)
	@$(COMPOSE) restart api

logs: ## Mostra os logs da stack (SERVICE=api para filtrar)
	@$(COMPOSE) logs -f --tail=200 $(SERVICE)

ps: ## Situação dos containers
	@$(COMPOSE) ps

reset: ## Volta os sistemas da Nimbus ao estado inicial (POST /admin/reset)
	@curl -fsS -X POST http://localhost:$(NIMBUS_SISTEMAS_PORT)/admin/reset && echo

clean: ## Para a stack e apaga volumes, var/ e artefatos locais
	@$(COMPOSE) down -v --remove-orphans
	@rm -rf var .mermaid-out .pytest_cache .ruff_cache
	@echo "[OK] limpo"

# --- local run (without Docker) ----------------------------------------------------------------
.PHONY: run-local stop-local
run-local: ## Sobe sistemas, diretório e API com uv, sem Docker (logs em var/*.log)
	@mkdir -p var
	@bash scripts/check_ports.sh API_PORT=$(API_PORT) NIMBUS_SISTEMAS_PORT=8100 NIMBUS_DIRETORIO_PORT=8765
	@nohup $(RUN) nimbus-sistemas > var/nimbus-sistemas.log 2>&1 & echo $$! > var/nimbus-sistemas.pid
	@nohup $(RUN) nimbus-diretorio > var/nimbus-diretorio.log 2>&1 & echo $$! > var/nimbus-diretorio.pid
	@sleep 3
	@nohup $(RUN) access-pipeline-api > var/api.log 2>&1 & echo $$! > var/api.pid
	@for i in $$(seq 1 60); do \
	  curl -fs -o /dev/null http://localhost:$(API_PORT)/health 2>/dev/null && break; \
	  kill -0 $$(cat var/api.pid) 2>/dev/null || break; \
	  sleep 1; \
	done
	@curl -fs -o /dev/null http://localhost:$(API_PORT)/health 2>/dev/null || { \
	  echo "[ERRO] API não subiu. Últimas linhas de var/api.log:" >&2; tail -20 var/api.log >&2; \
	  $(MAKE) stop-local >/dev/null; exit 1; }
	@echo "[OK] rodando localmente: API http://localhost:$(API_PORT)/docs (pare com make stop-local)"

stop-local: ## Para os processos iniciados por make run-local
	@killtree() { local child; for child in $$(pgrep -P "$$1" 2>/dev/null); do killtree "$$child"; done; kill -INT "$$1" 2>/dev/null || true; }; \
	for name in api nimbus-diretorio nimbus-sistemas; do \
	  if [[ -f var/$$name.pid ]]; then killtree "$$(cat var/$$name.pid)"; rm -f var/$$name.pid; fi; \
	done; sleep 1
	@echo "[OK] processos locais parados"

# --- tests ------------------------------------------------------------------------------------
# Every test target brings the stack up first and down afterwards (even on failure),
# then reports the result. NO_STACK=1 skips up/down (for example, to reuse a running stack).
define with_stack
	@status=0; \
	if [[ "$(NO_STACK)" != "1" ]]; then $(MAKE) up || exit 1; fi; \
	$(1) || status=$$?; \
	if [[ "$(NO_STACK)" != "1" ]]; then $(MAKE) down || true; fi; \
	echo; \
	if [[ $$status -eq 0 ]]; then echo "[OK] $(2): todos os testes passaram"; else echo "[ERRO] $(2): houve falhas (código $$status). Veja o relatório acima." >&2; fi; \
	exit $$status
endef

INTEGRATION_ENV := API_URL=http://localhost:$(API_PORT) NIMBUS_SISTEMAS_URL=http://localhost:$(NIMBUS_SISTEMAS_PORT) \
	API_RESTART_CMD="docker compose restart api"

.PHONY: test test-unit test-integration
test-unit: ## Testes unitários (sobe e derruba a stack em volta)
	$(call with_stack,$(RUN) pytest tests/unit testes -v -p no:cacheprovider,testes unitários)

test-integration: ## Testes de integração: fluxo do avaliador, passos 1 a 12 (sobe e derruba a stack)
	$(call with_stack,$(INTEGRATION_ENV) $(RUN) pytest tests/integration -v -p no:cacheprovider,testes de integração)

test: ## Unitários + integração (sobe e derruba a stack uma vez)
	$(call with_stack,$(RUN) pytest tests/unit testes -v -p no:cacheprovider && $(INTEGRATION_ENV) $(RUN) pytest tests/integration -v -p no:cacheprovider,todos os testes)

# --- quality -------------------------------------------------------------------------------------
.PHONY: lint format toc check-toc doc-refs check-doc-refs validate-mermaid check-protected check-secrets verify-all
lint: ## Ruff (lint + formatação) e shellcheck, se instalado
	@$(RUN) ruff check access_pipeline tests scripts
	@$(RUN) ruff format --check access_pipeline tests scripts
	@if shellcheck --version >/dev/null 2>&1; then shellcheck scripts/*.sh && echo "[OK] shellcheck"; else echo "[AVISO] shellcheck não instalado: pulando"; fi

format: ## Formata o código com ruff
	@$(RUN) ruff check --fix access_pipeline tests scripts
	@$(RUN) ruff format access_pipeline tests scripts

toc: ## Gera/atualiza o TOC de todos os .md (idempotente)
	@$(RUN) python scripts/toc.py

check-toc: ## Falha se algum .md estiver com o TOC desatualizado
	@$(RUN) python scripts/toc.py --check && echo "[OK] TOCs atualizados"

doc-refs: ## Corrige as linhas das referências [arquivo › símbolo](caminho#Lnn) nos .md
	@$(RUN) python scripts/doc_refs.py

check-doc-refs: ## Falha se a doc citar símbolo/arquivo inexistente, linha errada ou link quebrado
	@$(RUN) python scripts/doc_refs.py --check

validate-mermaid: ## Valida os diagramas Mermaid com a imagem Docker do mermaid-cli
	@bash scripts/validate_mermaid.sh

check-protected: ## dados/, nimbus/ e testes/ idênticos ao base e nenhum import de nimbus na solução
	@if git cat-file -e $(BASE_COMMIT) 2>/dev/null; then \
	  git diff --quiet $(BASE_COMMIT) -- $(PROTECTED) || { echo "[ERRO] pastas protegidas alteradas:" >&2; git diff --stat $(BASE_COMMIT) -- $(PROTECTED) >&2; exit 1; }; \
	else echo "[AVISO] commit base $(BASE_COMMIT) indisponível (clone raso?): pulando a comparação"; fi
	@if grep -rnE '^\s*(from|import)\s+nimbus\b' access_pipeline; then echo "[ERRO] a solução não pode importar nimbus" >&2; exit 1; fi
	@echo "[OK] pastas protegidas intactas e nenhum import de nimbus"

check-secrets: ## .env fora do Git e .env.example sem valores
	@if git ls-files --error-unmatch .env >/dev/null 2>&1; then echo "[ERRO] .env está versionado! Rode: git rm --cached .env" >&2; exit 1; fi
	@if grep -vE '^\s*(#|$$)' .env.example | grep -E '=.+' ; then echo "[ERRO] .env.example tem valores (acima)" >&2; exit 1; fi
	@if git grep -nE 'AIza[0-9A-Za-z_-]{30,}' -- . ':!*.lock' >/dev/null 2>&1; then echo "[ERRO] possível chave do Google versionada:" >&2; git grep -nE 'AIza[0-9A-Za-z_-]{30,}' >&2; exit 1; fi
	@echo "[OK] nenhum segredo versionado"

verify-all: check-version check-protected check-secrets check-toc check-doc-refs lint ## Todas as checagens estáticas da entrega
	@echo "[OK] verificações estáticas concluídas"
