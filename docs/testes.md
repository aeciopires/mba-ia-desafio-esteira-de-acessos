# Testes

<!-- TOC -->

- [Testes](#testes)
  - [Como rodar](#como-rodar)
  - [Integração sem gastar cota do Gemini](#integração-sem-gastar-cota-do-gemini)
  - [O que cada teste de integração confere](#o-que-cada-teste-de-integração-confere)

<!-- TOC -->

> **Analogia:** testes unitários são a **inspeção de cada peça na bancada**, rápida e sem ligar a fábrica. Testes de integração são o **test-drive do carro montado**: ligam tudo e percorrem o mesmo caminho do avaliador, do passo 1 ao 12.

```mermaid
flowchart TB
    subgraph U["Unitários · tests/unit (≈2 s, sem rede)"]
        U1[política e e-mail]
        U2[clientes dos sistemas contra fakes<br/>com indisponivel / grava_e_falha]
        U3[validação no diretório fake]
        U4[API completa in-process<br/>modelo offline + fakes + reinício]
        U5[TOC, repositório, versão, store]
    end
    subgraph I["Integração · tests/integration (≈30 s)"]
        I1[passos 1–11 do avaliador<br/>contra a stack real]
        I2[nimbus-verificar com código 0]
        I3[/admin/registro: paralelo e sem duplicado/]
    end
    M1[make up] --> U & I --> M2[make down]
```

## Como rodar

| Comando | O que faz |
|---|---|
| `make test-unit` | `make up` → `pytest tests/unit testes` → `make down` → resultado |
| `make test-integration` | `make up` → `pytest tests/integration` (com reinício da API via `docker compose restart api`) → `make down` |
| `make test` | `make up` → unitários + integração → `make down` |
| `NO_STACK=1 make test-unit` | Roda sem subir/derrubar a stack (útil com a stack já no ar) |

O `make down` roda **mesmo quando os testes falham**, e o código de saída do `make` é o dos testes.

Sem make:

```bash
uv run pytest tests/unit testes                 # unitários (não precisam de serviços)
uv run nimbus-sistemas & uv run nimbus-diretorio &
uv run pytest tests/integration                 # sobe a própria API se não houver uma em API_URL
```

## Integração sem gastar cota do Gemini

```bash
make test EXTRACTOR_MODEL=offline-rules
```

O modelo `offline-rules` é determinístico e só existe para testes (veja [fluxo-agentes.md](fluxo-agentes.md#modelo-offline-só-para-testes)). Para a validação final, use o Gemini (`EXTRACTOR_MODEL` vazio ou com o modelo escolhido, mais `GOOGLE_API_KEY` no `.env`).

## O que cada teste de integração confere

| Teste | Passo | Conferências |
|---|---|---|
| `test_step01_reset_and_marcos_initial_accesses` | 1 | Reset e acessos iniciais do Marcos |
| `test_step02_complete_admission_runs_in_parallel` | 2 | Conclui sem pendência, verificador = 0, intervalos sobrepostos |
| `test_step03_missing_team_asks_hr_and_creates_nothing` | 3 | `dado_faltante` e nada criado |
| `test_step04_unknown_team_asks_again_then_completes` | 4 | "Jurídico" gera nova pergunta; "Dados" conclui; resposta antiga = 409 |
| `test_step05_sensitive_access_waits_for_manager` | 5 | `aprovacao`, Sofia Arantes, não sensíveis criados, sensíveis ausentes |
| `test_step06_refusal_completes_without_sensitive` | 6 | Recusa conclui, `--sem-sensiveis` = 0 |
| `test_step07_pending_survives_restart_and_second_answer_is_409` | 7 | Reinício, aprovação, verificador = 0, segunda resposta = 409 sem chamadas novas |
| `test_step08_failures_do_not_duplicate` | 8 | Chat indisponível + nuvem grava-e-falha: 1 registro por canal/papel, nenhum `duplicado` |
| `test_step09_offboarding_leaves_nothing_and_spares_others` | 9 | Marcos sem acessos, Priscila intacta |
| `test_step10_offboarding_with_email_down` | 10 | E-mail indisponível, Priscila desligada |
| `test_step11_trail_and_directory_log` | 11 | Trilha com pedido estruturado, decisão e chamadas; log do diretório |
| `test_contract_404_and_no_duplicates_overall` | — | `404` nas três rotas e nenhum `duplicado` em toda a execução |

O passo 12 (repositório) é coberto por [test_repository.py](../tests/unit/test_repository.py) e por `make verify-all`.
