# Configuração

<!-- TOC -->

- [Configuração](#configuração)
  - [Variáveis da aplicação](#variáveis-da-aplicação)
  - [Portas e como trocá-las](#portas-e-como-trocá-las)
  - [Escolher o modelo](#escolher-o-modelo)

<!-- TOC -->

Toda a configuração vem de variáveis de ambiente, lidas do `.env` na raiz ([config.py › Settings](../access_pipeline/config.py#L18)). O `.env` **não é versionado**. O [.env.example](../.env.example) lista os nomes, sem valores.

> **Analogia:** o `.env` é o **painel de controle** da máquina. Os valores padrão já deixam tudo funcionando, e você só mexe no botão que precisa (a chave do Gemini é o único obrigatório).

## Variáveis da aplicação

| Variável | Padrão | Descrição |
|---|---|---|
| `GOOGLE_API_KEY` | — (**obrigatória**) | Chave do Google AI Studio |
| `EXTRACTOR_MODEL` | `gemini-2.5-flash` | Modelo do agente. `offline-rules` usa o leitor determinístico de testes |
| `EXTRACTOR_MAX_ATTEMPTS` | `5` | Tentativas do agente em erros transitórios (429 por minuto, 503) e saída vazia; espera exponencial de 2 s até 30 s, cerca de 30 s no total, o bastante para a janela de 1 minuto do plano gratuito |
| `API_HOST` | `127.0.0.1` | Interface da API (`0.0.0.0` no Docker) |
| `API_PORT` | `8000` | Porta da API |
| `NIMBUS_SISTEMAS_URL` | `http://localhost:8100` | Endereço dos sistemas simulados |
| `NIMBUS_DIRETORIO_URL` | `http://localhost:8765/mcp` | Endereço do diretório MCP (termina em `/mcp`) |
| `DATA_DIR` | `./dados` | Onde está `politica.json` |
| `VAR_DIR` | `./var` | SQLite das sessões, pedidos e trilha |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` |
| `LOG_FORMAT` | `text` | `text` ou `json` (o Docker usa `json` para o Loki) |
| `RETRY_MAX_ATTEMPTS` | `8` | Tentativas por escrita na admissão |
| `OFFBOARDING_RETRY_MAX_ATTEMPTS` | `30` | Tentativas por escrita no desligamento ("insiste até concluir") |
| `RETRY_BASE_DELAY_S` / `RETRY_MAX_DELAY_S` | `0.3` / `5` | Backoff exponencial com jitter |
| `SYSTEMS_HTTP_TIMEOUT_S` | `10` | Timeout de cada chamada aos sistemas |
| `OTEL_ENABLED` | `false` (`true` no Docker) | Exporta traces via OTLP |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4317` | Coletor OTLP (Jaeger) |
| `OTEL_SERVICE_NAME` | `access-pipeline` | Nome do serviço nos traces |

## Portas e como trocá-las

Se uma porta estiver em uso, `make up` (via `make check-ports`) e a própria API param com uma mensagem que diz **qual porta, qual processo e qual variável mudar**:

```
[ERRO] Porta 3000 (GRAFANA_PORT) já está em uso por grafana (pid 1234).
       Encerre o processo ou defina outra porta: GRAFANA_PORT=<porta livre> no .env (veja docs/configuracao.md).
```

| Variável | Padrão | Serviço |
|---|---|---|
| `API_PORT` | `8000` | API |
| `NIMBUS_SISTEMAS_PORT` | `8100` | Porta **publicada no host** pelos sistemas (só Docker) |
| `NIMBUS_DIRETORIO_PORT` | `8765` | Porta **publicada no host** pelo diretório (só Docker) |
| `PROMETHEUS_PORT` | `9090` | Prometheus |
| `GRAFANA_PORT` | `3000` | Grafana |
| `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` | `admin` / `admin` | Login do Grafana |
| `JAEGER_UI_PORT` | `16686` | Interface do Jaeger |
| `OTLP_GRPC_PORT` / `OTLP_HTTP_PORT` | `4317` / `4318` | Recepção OTLP do Jaeger |
| `LOKI_PORT` | `3100` | Loki |
| `ALLOY_PORT` | `12345` | Interface do Grafana Alloy |

> **Atenção:** os serviços da Nimbus (`uv run nimbus-sistemas` e `uv run nimbus-diretorio`) usam portas **fixas no código** (`8100` e `8765`), e a pasta `nimbus/` não pode ser alterada. Fora do Docker, se essas portas estiverem ocupadas, libere-as. No Docker, `NIMBUS_SISTEMAS_PORT`/`NIMBUS_DIRETORIO_PORT` mudam apenas a porta publicada no host. Nesse caso, ajuste também `NIMBUS_SISTEMAS_URL` para o verificador (`uv run nimbus-verificar --url ...`).

## Escolher o modelo

O modelo de cada agente é escolha do projeto, e a cota gratuita é **diária e por modelo**. Antes de fixar `EXTRACTOR_MODEL`, meça latência e acerto nos pedidos do avaliador:

```bash
uv run python scripts/measure_models.py --list                                   # modelos disponíveis para a chave
uv run python scripts/measure_models.py --models gemini-2.5-flash gemini-2.5-flash-lite
```

O script ([measure_models.py](../scripts/measure_models.py)) roda o agente real, com a mesma instrução e o mesmo schema da API, sobre 7 casos (incluindo "Jurídico" e o diálogo com o RH) e mostra acertos e latência. Use um modelo para desenvolver e outro para a validação final, para não esgotar a cota no meio do fluxo do avaliador.
