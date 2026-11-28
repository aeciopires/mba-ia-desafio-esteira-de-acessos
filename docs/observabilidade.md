# Observabilidade

<!-- TOC -->

- [Observabilidade](#observabilidade)
  - [Métricas (Prometheus)](#métricas-prometheus)
  - [Dashboards (Grafana)](#dashboards-grafana)
  - [Traces (Jaeger)](#traces-jaeger)
  - [Logs (Loki)](#logs-loki)

<!-- TOC -->

> **Analogia:** métricas são o **painel do carro** (velocímetro, combustível). Traces são o **GPS da viagem** (por onde cada pedido passou e quanto tempo levou em cada trecho). Logs são o **diário de bordo** (o que aconteceu, em palavras). O Grafana é o **para-brisa**, onde os três aparecem juntos, e o `trace_id` liga uma anotação do diário ao trecho do GPS.

```mermaid
flowchart LR
    API[API + ADK] -- "/metrics (pull a cada 5s)" --> P[Prometheus]
    API -- "OTLP gRPC :4317 (spans do ADK, FastAPI, httpx)" --> J[Jaeger]
    API -- "stdout JSON (pedido_id, trace_id)" --> D[(Docker logs)]
    D --> A[Grafana Alloy] --> L[Loki]
    P & J & L --> G[Grafana]
    L -. "trace_id → link" .-> J
    J -. "trace → logs" .-> L
```

Tudo sobe com `make up`. O avaliador não confere os dashboards: eles servem para acompanhar a execução.

## Métricas (Prometheus)

Definidas em [telemetry.py](../access_pipeline/telemetry.py) e expostas em `GET /metrics`.

| Métrica | Tipo | O que mede |
|---|---|---|
| `adk_model_calls_total{agent,model,status}` | counter | Chamadas ao Gemini ([metrics_plugin.py › MetricsPlugin](../access_pipeline/plugins/metrics_plugin.py#L12)) |
| `adk_model_latency_seconds` | histogram | Latência por chamada ao modelo |
| `adk_tokens_total{kind}` | counter | Tokens de entrada e saída |
| `adk_agent_runs_total`, `adk_tool_calls_total`, `adk_run_errors_total` | counter | Execuções de agentes, ferramentas e erros do ADK |
| `pipeline_requests_opened_total` / `pipeline_requests_total{type,status}` | counter | Pedidos abertos e concluídos/falhos |
| `pipeline_pending{type}` | gauge | Pedidos esperando RH ou gestor |
| `pipeline_hr_questions_total{reason}` | counter | Perguntas ao RH por motivo |
| `pipeline_approvals_total{decision}` | counter | Aprovações e recusas |
| `pipeline_access_changes_total{system,action,result}` | counter | Acessos criados/revogados |
| `pipeline_system_calls_total{system,operation,outcome}` | counter | Tentativas HTTP nos sistemas |
| `pipeline_system_retries_total{system,reason}` | counter | Falhas transitórias que geraram retentativa |
| `pipeline_system_call_seconds`, `pipeline_branch_duration_seconds` | histogram | Latência por chamada e por ramo paralelo |
| `pipeline_directory_queries_total{tool,status}` | counter | Consultas MCP ao diretório |

## Dashboards (Grafana)

Endereço: <http://localhost:3000> (login padrão admin/admin, ou acesso anônimo de leitura).

Provisionados como código em [docker/observability/grafana](../docker/observability/grafana), na pasta **Esteira de acessos**:

- **Esteira de acessos – negócio:** pedidos, pendências, aprovações, mudanças de acesso, retentativas, latência e duração dos ramos paralelos.
- **Esteira de acessos – ADK e LLM:** chamadas ao modelo, latência p50/p95, tokens e erros.
- **Esteira de acessos – logs e traces:** logs da API e da Nimbus no Loki. Ao abrir os detalhes de uma linha, o campo `trace_id` traz o link **"Ver trace no Jaeger"**.

## Traces (Jaeger)

Endereço: <http://localhost:16686>.

Com `OTEL_ENABLED=true` (padrão no Docker), [telemetry.py › setup_tracing](../access_pipeline/telemetry.py#L54) registra um `TracerProvider` OTLP. O ADK cria spans próprios (`invoke_agent extractor`, `invoke_node apply_policy`, `generate_content <modelo>`), e o FastAPI e o httpx são instrumentados. Um pedido aparece como **um trace** com o grafo inteiro, incluindo as chamadas paralelas aos sistemas.

## Logs (Loki)

No Docker, a API escreve logs JSON (`LOG_FORMAT=json`) com `pedido_id`, `trace_id` e `span_id` ([logging_setup.py](../access_pipeline/logging_setup.py)). O Alloy ([config.alloy](../docker/observability/alloy/config.alloy)) lê os logs dos containers do projeto e envia ao Loki com `service`, `level` e os metadados estruturados `pedido_id`/`trace_id`.

Consultas úteis no Grafana (Explore → Loki):

```
{service="api"} | json | level="ERROR"
{service="api"} | pedido_id="<id do pedido>"
{service="api"} |= "falha transitória"
```
