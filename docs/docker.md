# Docker e Docker Compose

<!-- TOC -->

- [Docker e Docker Compose](#docker-e-docker-compose)
  - [Topologia](#topologia)
  - [Imagem e plataformas](#imagem-e-plataformas)
  - [Comandos](#comandos)
  - [macOS com Colima](#macos-com-colima)

<!-- TOC -->

## Topologia

> **Analogia:** os serviços da Nimbus só atendem quem está **dentro da mesma sala** (escutam em `127.0.0.1`, fixo no código). Por isso a API, o diretório e um **porteiro** (gateway) dividem a sala dos sistemas (o mesmo *network namespace*). O porteiro fica na porta da sala e repassa para dentro quem chega de fora (o host, o verificador, o avaliador).

```mermaid
flowchart LR
    subgraph host["Host (Ubuntu ou macOS + Colima)"]
        U([avaliador / curl / nimbus-verificar])
    end
    subgraph ns["namespace de rede de nimbus-sistemas"]
        SIS[nimbus-sistemas<br/>127.0.0.1:8100]
        DIR[nimbus-diretorio<br/>127.0.0.1:8765]
        API[api<br/>0.0.0.0:8000]
        GW[nimbus-gateway<br/>IP da interface :8100/:8765<br/>→ 127.0.0.1]
    end
    subgraph obs["rede nimbus"]
        PR[prometheus :9090]
        JA[jaeger :16686 / OTLP :4317]
        LO[loki :3100]
        AL[alloy]
        GR[grafana :3000]
    end
    U -- ":8100 / :8765" --> GW --> SIS & DIR
    U -- ":8000" --> API
    API -- localhost --> SIS & DIR
    API -- OTLP --> JA
    PR -- "scrape /metrics" --> API
    AL -- "docker logs" --> LO
    GR --> PR & JA & LO
```

| Serviço | Imagem | Função |
|---|---|---|
| `nimbus-sistemas` | `nimbus-access-pipeline:<VERSION>` | `nimbus-sistemas` (dono do namespace de rede; publica 8100, 8765 e 8000) |
| `nimbus-diretorio` | idem | `nimbus-diretorio` (MCP) |
| `nimbus-gateway` | idem | [forward.py](../docker/gateway/forward.py): encaminha IP:8100/8765 → 127.0.0.1 |
| `api` | idem | `access-pipeline-api` |
| `prometheus` | `prom/prometheus:v3.16.0` | Métricas |
| `jaeger` | `jaegertracing/jaeger:2.20.0` | Traces (veja [limitacoes-adk.md](limitacoes-adk.md)) |
| `loki` | `grafana/loki:3.7.10` | Logs |
| `alloy` | `grafana/alloy:v1.21.3` | Coleta logs dos containers |
| `grafana` | `grafana/grafana:13.2.6` | Dashboards, traces e logs correlacionados |

A pasta `var/` do host é montada em `/app/var`, então `var/diretorio-consultas.log` e os bancos SQLite ficam visíveis no host e sobrevivem a `make down`/`make up`. Os containers da aplicação rodam com o seu UID/GID (`make up` exporta `UID`/`GID`).

## Imagem e plataformas

- [docker/Dockerfile](../docker/Dockerfile): base `python:3.12.16-slim-trixie`, `uv 0.13.10` da imagem oficial, `uv sync --frozen --no-dev`, usuário não-root, `HEALTHCHECK` e label `org.opencontainers.image.version` lida de `VERSION`.
- `make build`: imagem para a arquitetura local, com tags `nimbus-access-pipeline:<VERSION>` e `:latest`.
- `make build-multiarch`: `linux/amd64` + `linux/arm64` com `docker buildx`. Para publicar num registry: `make build-multiarch PUSH=1 IMAGE_REPO=registry/usuario/nimbus-access-pipeline`.

| Host | Arquitetura da imagem | Runtime |
|---|---|---|
| Ubuntu 22.04 / 24.04 / 26.04 (amd64) | `linux/amd64` | Docker Engine + plugin Compose |
| macOS Intel | `linux/amd64` | Colima + Docker CLI + Compose |
| macOS Apple Silicon | `linux/arm64` | Colima (`--arch aarch64`, padrão) + Docker CLI + Compose |

## Comandos

```bash
make up        # check-os, check-dependencies, env, check-ports, build e docker compose up -d --wait
make ps        # situação
make logs SERVICE=api
make restart   # reinicia só a API (pendências sobrevivem: estão em var/)
make down      # para tudo
make clean     # para e apaga volumes e var/
```

Sem make: `docker compose build && docker compose up -d --wait` (exporte `UID` e `GID` antes, ou os containers usam 1000:1000).

## macOS com Colima

```bash
brew install colima docker docker-compose docker-buildx
colima start --cpu 4 --memory 6     # Apple Silicon e Intel
make up
```

O `docker compose` instalado pelo Homebrew precisa ser registrado como plugin do Docker CLI (veja [REQUIREMENTS-macos.md](requirements/REQUIREMENTS-macos.md)). No host, o socket do Colima fica em `~/.colima/default/docker.sock` (o contexto `colima` do Docker CLI já aponta para ele). O volume do Alloy (`/var/run/docker.sock`) é resolvido **dentro da VM do Colima**, onde esse caminho existe, então não é preciso mudar nada. `DOCKER_SOCKET` só serve para quem usa outro runtime com o socket em outro lugar.
