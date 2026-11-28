# Como contribuir

<!-- TOC -->

- [Como contribuir](#como-contribuir)
  - [Preparar o ambiente](#preparar-o-ambiente)
  - [Convenções](#convenções)
  - [Fluxo de trabalho](#fluxo-de-trabalho)
  - [Estrutura](#estrutura)

<!-- TOC -->

## Preparar o ambiente

```bash
make check-os            # sistema suportado? (Ubuntu 22.04/24.04/26.04 amd64, macOS amd64/arm64)
make check-dependencies  # o que falta e a URL oficial para instalar
make install             # mise + Python + uv (no seu usuário) + dependências + .env
```

Instalação manual por sistema: [REQUIREMENTS.md](REQUIREMENTS.md).

## Convenções

- **Documentação em pt-BR**, **código e comentários em en-US**.
- **Nunca altere** `dados/`, `nimbus/` e `testes/`, e nunca importe `nimbus` no código da solução (`make check-protected`).
- O diretório é consultado **só pelo MCP**, e a política é aplicada **só em código**.
- Mantenha o contrato da API exatamente como em [docs/api.md](docs/api.md).
- **Versões exatas** em tudo: `pyproject.toml`/`uv.lock`, `.mise.toml` e tags de imagens Docker.
- A versão do projeto fica no arquivo `VERSION`. Para mudá-la, rode `make bump-version NEW_VERSION=x.y.z`.
- Nenhum segredo no Git: o `.env` é ignorado, e o `.env.example` só tem nomes (`make check-secrets`).
- Todo `.md` tem TOC entre duas tags `<!-- TOC -->`, gerado com `make toc`.
- Diagramas Mermaid trazem uma analogia para iniciantes e são validados com `make validate-mermaid`.
- Referências a código nos `.md` usam `[arquivo › símbolo](caminho#Lnn)`. Rode `make doc-refs` para atualizar as linhas.
- Mensagens de erro trazem código (`E-...`), causa e dica. Novos códigos vão para [docs/troubleshooting.md](docs/troubleshooting.md).

## Fluxo de trabalho

1. Crie uma branch a partir de `main`: `git switch -c feat/minha-mudanca`.
2. Faça a mudança, com testes (unitários em `tests/unit`; integração em `tests/integration` se mudar um fluxo do avaliador).
3. Atualize a documentação e os diagramas afetados.
4. Rode as verificações:

   ```bash
   make format
   make verify-all        # versão, pastas protegidas, segredos, TOC, referências e lint
   make validate-mermaid  # se mexeu em diagramas
   make test              # sobe a stack, roda unitários + integração e derruba
   ```

   Para economizar cota do Gemini durante o desenvolvimento: `make test EXTRACTOR_MODEL=offline-rules`.

5. Abra o PR descrevendo o que mudou e como foi testado.

## Estrutura

Veja [docs/arquitetura.md](docs/arquitetura.md#estrutura-de-pastas).
