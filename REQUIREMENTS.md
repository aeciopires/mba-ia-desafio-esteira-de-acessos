# Pré-requisitos

<!-- TOC -->

- [Pré-requisitos](#pré-requisitos)
  - [Caminho automático](#caminho-automático)
  - [O que é necessário](#o-que-é-necessário)

<!-- TOC -->

Os pré-requisitos dependem do sistema operacional. Primeiro descubra se o seu é suportado:

```bash
make check-os
```

| Sistema | Arquitetura | Guia |
|---|---|---|
| Ubuntu 22.04, 24.04 e 26.04 | amd64 (x86_64) | [docs/requirements/REQUIREMENTS-ubuntu.md](docs/requirements/REQUIREMENTS-ubuntu.md) |
| macOS (Docker via **Colima**) | amd64 (Intel) e arm64 (Apple Silicon) | [docs/requirements/REQUIREMENTS-macos.md](docs/requirements/REQUIREMENTS-macos.md) |

## Caminho automático

```bash
make check-os              # sistema suportado?
make check-dependencies    # o que falta (com a URL oficial de instalação)
make install               # instala mise, Python e uv no seu usuário + dependências do projeto
```

`make install` **não instala nada globalmente** e não usa `sudo`. Docker, Docker Compose e Colima são instalados pelo sistema operacional, e os guias acima trazem o passo a passo oficial.

## O que é necessário

| Software | Para quê | Quem instala |
|---|---|---|
| mise | Fixa as versões de Python e uv do projeto (`.mise.toml`) | `make install` (ou manual) |
| Python 3.12 | Executar a API e a Nimbus | mise |
| uv | Dependências Python (`pyproject.toml`/`uv.lock`) | mise |
| Docker Engine + plugin Compose v2 | `make up` (stack completa) | Sistema operacional |
| Colima (só macOS) | VM que roda o Docker no lugar do Docker Desktop | Homebrew |
| make, curl, git | Automação | Sistema operacional |
| Chave do Google AI Studio | Modelo Gemini do agente | <https://aistudio.google.com/apikey> |

Sem Docker, o projeto roda só com Python 3.12 + uv (veja "Opção A" no [README.md](README.md#opção-a-só-com-uv-sem-docker-sem-make)).
