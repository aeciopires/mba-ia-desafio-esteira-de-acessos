# Glossário

<!-- TOC -->

- [Glossário](#glossário)

<!-- TOC -->

Termos usados no projeto, cada um com uma analogia para quem está começando.

| Termo | O que é | Analogia |
|---|---|---|
| **Agente (LlmAgent)** | Componente do ADK que chama um modelo de linguagem com uma instrução | Um estagiário que lê e preenche formulários |
| **output_schema** | Formato obrigatório da resposta do agente (`ExtractedRequest`) | O formulário com campos fixos: não dá para escrever fora das caixas |
| **Workflow / grafo** | Conjunto de nós ligados por arestas, executado pelo ADK 2 | O mapa da linha de montagem |
| **Nó (FunctionNode)** | Uma função Python que é uma etapa do grafo | Uma estação da linha de montagem |
| **Rota** | Valor emitido por um nó que escolhe a próxima aresta | A placa de desvio na estrada |
| **Fan-out / ramos paralelos** | Um nó dispara vários nós ao mesmo tempo | Dividir o trabalho entre bancadas |
| **JoinNode (junção)** | Nó que espera todos os predecessores terminarem | O conferente que só libera quando todas as partes chegaram |
| **RequestInput** | Pausa do grafo esperando uma resposta humana | Pedir uma assinatura e esperar |
| **Runner / App** | Quem executa o workflow e guarda os eventos na sessão | O gerente de turno com o livro de ponto |
| **Sessão resumível** | Estado salvo em disco que permite continuar depois de reiniciar | Marcar a página do livro antes de fechar |
| **Plugin (hooks)** | Código chamado pelo ADK antes/depois de modelo, ferramenta e agente | Câmeras de segurança nos corredores |
| **MCP** | Protocolo pelo qual o diretório da Nimbus expõe ferramentas de consulta | O telefone oficial do cadastro de funcionários |
| **Política** | `dados/politica.json`: o que cada time e nível recebe | O manual da fábrica |
| **Acesso sensível** | Acesso que só entra com aprovação do gestor | Peça guardada em gaveta trancada |
| **Idempotência** | Repetir a mesma operação não muda o resultado | Apertar o botão do elevador várias vezes: ele vem uma vez só |
| **Idempotency-Key** | Cabeçalho que identifica uma operação para que a repetição devolva o resultado anterior | O número do protocolo: pedir de novo com o mesmo número não abre outro chamado |
| **Ler antes de escrever** | Conferir o estado antes de criar algo, e de novo após erro | Olhar se a etiqueta já está colada antes de colar outra |
| **Backoff com jitter** | Esperar cada vez mais (e um pouco aleatório) entre tentativas | Ligar de novo para um número ocupado, esperando um pouco mais a cada vez |
| **Trilha de auditoria** | Registro em ordem de tudo o que aconteceu num pedido | A caixa-preta do avião |
| **Métricas / traces / logs** | Números agregados / caminho de cada pedido / mensagens | Painel do carro / GPS da viagem / diário de bordo |
| **Network namespace** | A "sala de rede" de um container; quem divide a sala se vê por `localhost` | Colegas que dividem o mesmo escritório |
| **mise** | Gerenciador de versões de ferramentas (Python, uv) por projeto | A caixa de ferramentas etiquetada do projeto |
| **uv** | Gerenciador de pacotes e ambientes Python | O almoxarifado que entrega as peças certas |
| **Colima** | Máquina virtual leve que roda o Docker no macOS | Um galpão alugado onde a fábrica funciona |
