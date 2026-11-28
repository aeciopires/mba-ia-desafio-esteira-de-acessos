# Garantias

<!-- TOC -->

- [Garantias](#garantias)
  - [Garantia 1: quem decide acesso é a política](#garantia-1-quem-decide-acesso-é-a-política)
  - [Garantia 2: nada sensível sem o gestor](#garantia-2-nada-sensível-sem-o-gestor)
  - [Garantia 3: cada acesso acontece uma vez só](#garantia-3-cada-acesso-acontece-uma-vez-só)
  - [Garantia 4: os quatro sistemas em paralelo](#garantia-4-os-quatro-sistemas-em-paralelo)
  - [Garantia 5: desligamento não deixa sobra](#garantia-5-desligamento-não-deixa-sobra)
  - [Trilha de auditoria](#trilha-de-auditoria)

<!-- TOC -->

As cinco garantias do desafio e o código que sustenta cada uma. A regra geral é que o **modelo só lê**. Tudo o que decide ou executa acesso é código determinístico, coberto por testes unitários ([tests/unit](../tests/unit)) e pelo fluxo do avaliador ([tests/integration](../tests/integration)).

## Garantia 1: quem decide acesso é a política

> **Analogia:** o recepcionista (modelo) só preenche o formulário com nome, time e nível. Quem diz quais peças a pessoa recebe é o **manual da fábrica** (`politica.json`), lido por uma máquina (código) que não interpreta nada.

- Cálculo: [engine.py › compute_access_plan](../access_pipeline/policy/engine.py#L98) soma `todos` + `por_time[time]` + `por_nivel[nivel]`, remove repetidos e separa o que está em `sensiveis`.
- Entrada do cálculo: `time` e `nivel` **validados no diretório** por [validation.py › validate_extracted](../access_pipeline/workflow/validation.py#L48). Um valor que não existe vira pergunta ao RH, nunca chute.
- Nó do grafo: [nodes.py › apply_policy](../access_pipeline/workflow/nodes.py#L132).
- E-mail: [email.py › build_email](../access_pipeline/policy/email.py#L16) (primeiro nome + último sobrenome, sem acentos).
- Testes: [test_policy.py](../tests/unit/test_policy.py), [test_email.py](../tests/unit/test_email.py).

## Garantia 2: nada sensível sem o gestor

> **Analogia:** as peças perigosas ficam numa **gaveta trancada**. A linha segue montando o resto, e a gaveta só abre com a **assinatura do supervisor do time**. Se ele recusar, a peça não entra e o pedido termina normalmente. Se a fábrica fechar à noite, o pedido de assinatura continua na mesa no dia seguinte.

```mermaid
sequenceDiagram
    autonumber
    participant RH
    participant API
    participant WF as Workflow
    participant G as approval_gate
    participant S as Sistemas
    RH->>API: POST /pedidos (Beatriz, Plataforma, sênior)
    API->>WF: run
    par ramos não sensíveis
        WF->>S: e-mail, GitHub plataforma, chat, nuvem (sem deploy-producao)
    and ramo de aprovação
        WF->>G: approval_gate
        G-->>API: RequestInput(aprovacao, gestor=Sofia Arantes)
    end
    API-->>RH: 201 aguardando_resposta (não sensíveis já criados)
    Note over API: Ctrl+C e novo start: sessão e pendência estão em var/*.db
    RH->>API: POST /respostas {"aprovado": true|false}
    API->>API: claim_pending (atômico) — repetir dá 409
    API->>G: retoma só este nó
    alt aprovado
        G->>S: GitHub infraestrutura + nuvem deploy-producao (paralelo)
    else recusado
        G-->>WF: decisão registrada, nada criado
    end
    WF-->>API: concluido
```

- Pausa: [nodes.py › approval_gate](../access_pipeline/workflow/nodes.py#L175). O `RequestInput` leva `gestor` (vindo do MCP `consultar_time`) e `acessos_sensiveis`.
- Só o ramo pausa: um nó que espera humano no ADK 2 pausa só o próprio ramo, e os ramos irmãos (`provision_*`) terminam antes de a API responder.
- Retomada: [service.py › answer](../access_pipeline/api/service.py#L88) monta a `FunctionResponse` com o id da pendência e chama `run_async(..., invocation_id=...)`.
- Reinício: `App(resumability_config=ResumabilityConfig(is_resumable=True))` + `SqliteSessionService` em `var/adk-sessions.db` ([app.py › create_app](../access_pipeline/api/app.py#L75)).
- Resposta repetida: [db.py › claim_pending](../access_pipeline/store/db.py#L99) usa `BEGIN IMMEDIATE` e só aceita a pendência aberta. Fora isso, a resposta recebe `409` e não gera chamada aos sistemas.

## Garantia 3: cada acesso acontece uma vez só

> **Analogia:** antes de colar uma etiqueta, o operador **olha se ela já está lá**. Se a máquina travar no meio, ele não cola outra por garantia: **confere primeiro** e só então decide. Cada sistema exige um cuidado diferente.

| Sistema | Comportamento do sistema | Como o código evita duplicar | Código |
|---|---|---|---|
| E-mail | `201` cria, `409` se já existe | `409` conta como sucesso (inclusive quando foi a nossa tentativa anterior que gravou) | [email.py › ensure_account](../access_pipeline/systems/email.py#L16) |
| GitHub | `PUT` idempotente (`ja_era_membro`) | Repetir é seguro por natureza | [github.py › ensure_member](../access_pipeline/systems/github.py#L16) |
| Chat | `POST` sem chave duplica; com `Idempotency-Key` devolve o registro anterior | Confere o canal e envia **sempre a mesma chave** (`pedido:{id}:canal:{canal}:{email}`) | [chat.py › ensure_member](../access_pipeline/systems/chat.py#L32) |
| Nuvem | `POST` sempre cria, **sem chave** | **Lê antes de escrever** e, depois de `503`/`504`/timeout, **relê** em vez de reenviar | [cloud.py › ensure_role](../access_pipeline/systems/cloud.py#L28) |

```mermaid
sequenceDiagram
    autonumber
    participant B as provision_cloud
    participant N as Nuvem (grava_e_falha)
    B->>N: GET /nuvem/papeis?email=renata
    N-->>B: [] (papel ausente)
    B->>N: POST /nuvem/papeis {leitura-basica}
    N-->>B: 504 (mas gravou!)
    Note over B: não reenvia às cegas
    B->>N: GET /nuvem/papeis?email=renata
    N-->>B: [leitura-basica]
    Note over B: já está lá → sucesso, nenhum "duplicado"
```

- Política de retentativa: [http.py › write](../access_pipeline/systems/http.py#L119) repete só em `429/5xx`, timeout e erro de conexão, com backoff exponencial e jitter. Qualquer outro status interrompe com `E-SYSTEM-UNEXPECTED-RESPONSE`.
- Os papéis da nuvem de um mesmo pedido são atribuídos **em sequência** dentro do ramo, para que duas escritas do mesmo papel nunca corram juntas.
- Testes: [test_systems.py](../tests/unit/test_systems.py) e o passo 8 do fluxo do avaliador.

## Garantia 4: os quatro sistemas em paralelo

> **Analogia:** em vez de um operador andar de bancada em bancada, há **quatro operadores**, um em cada bancada, começando juntos. O pedido termina quando o mais lento termina, não depois da soma de todos.

- Fan-out e junção: [graph.py › build_workflow](../access_pipeline/workflow/graph.py#L27). `(apply_policy, (provision_email, provision_github, provision_chat, provision_cloud, approval_gate))` dispara os cinco ramos, e `JoinNode` espera todos.
- Evidência: no `GET /admin/registro`, as chamadas de sistemas diferentes têm `inicio`/`fim` sobrepostos (cada escrita leva cerca de 800 ms). O teste `test_step02_complete_admission_runs_in_parallel` confere isso.
- Retentativa: fica dentro de cada ramo (cliente HTTP), então um sistema lento não segura os outros.

## Garantia 5: desligamento não deixa sobra

> **Analogia:** no desligamento, a equipe de limpeza passa em **todas as salas que existem no mapa** (todos os times e canais da política), recolhe só os objetos **com o nome da pessoa** e insiste até a sala estar vazia, mesmo que a porta emperre algumas vezes.

- Escopo: [engine.py › revocation_scope](../access_pipeline/policy/engine.py#L122) (todos os times do GitHub, canais e papéis citados em qualquer bloco da política, inclusive `sensiveis`).
- Revogação: [provisioning.py › revoke](../access_pipeline/systems/provisioning.py#L63). O e-mail é apagado se existir. No GitHub e no chat, a pessoa é removida dos times e canais onde aparece. Na nuvem, **todas** as atribuições do e-mail são apagadas, e a lista é relida até ficar vazia.
- Ninguém mais é afetado: o e-mail vem do diretório (MCP `consultar_colaborador`), e toda remoção é filtrada por ele.
- Persistência: `OFFBOARDING_RETRY_MAX_ATTEMPTS` (padrão 30) para "insistir até concluir" (passo 10).

## Trilha de auditoria

> **Analogia:** a **caixa-preta do avião**: registra cada decisão e cada chamada, em ordem, e não se perde quando o avião (API) é desligado.

| Etapa | Quem grava | Conteúdo |
|---|---|---|
| `pedido_recebido` | API | Texto original |
| `consulta_diretorio` | Cliente MCP | Ferramenta, argumentos, se encontrou |
| `chamada_modelo` | `AuditPlugin` | Modelo, duração, tokens |
| `pedido_extraido` | `validate_request` | **Pedido estruturado** que o agente extraiu |
| `pergunta_rh` / `resposta_rh` | `ask_hr` | Pergunta e resposta |
| `pedido_validado` / `politica_aplicada` | nós | Pedido final e lista de acessos |
| `aprovacao_solicitada` / `decisao_gestor` | `approval_gate` | Gestor e decisão |
| `chamada_sistema` | Transporte HTTP | Sistema, operação, alvo, tentativa, status HTTP, resultado |
| `ramo_concluido` / `pedido_concluido` / `pedido_falhou` | nós / API | Resultado |

Consulta: `GET /pedidos/{id}/trilha` ([service.py › trail](../access_pipeline/api/service.py#L127)).
