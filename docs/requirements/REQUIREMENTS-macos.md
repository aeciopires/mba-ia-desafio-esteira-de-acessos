# Pré-requisitos no macOS (Intel amd64 · Apple Silicon arm64)

<!-- TOC -->

- [Pré-requisitos no macOS (Intel amd64 · Apple Silicon arm64)](#pré-requisitos-no-macos-intel-amd64--apple-silicon-arm64)
  - [Caminho automático (recomendado)](#caminho-automático-recomendado)
  - [Instalação manual](#instalação-manual)
    - [1. Command Line Tools (make, git, curl)](#1-command-line-tools-make-git-curl)
    - [2. Homebrew](#2-homebrew)
    - [3. mise, Python 3.12 e uv](#3-mise-python-312-e-uv)
    - [4. Colima + Docker CLI + Compose + Buildx](#4-colima--docker-cli--compose--buildx)
    - [5. Chave do Gemini](#5-chave-do-gemini)
  - [Observações](#observações)
  - [Conferir](#conferir)

<!-- TOC -->

No macOS, o Docker roda dentro de uma VM do **Colima**, no lugar do Docker Desktop. A imagem do projeto é multi-arquitetura (`linux/amd64` e `linux/arm64`), então funciona nativamente nos dois tipos de Mac.

## Caminho automático (recomendado)

```bash
xcode-select --install   # make, git e curl (Command Line Tools), se ainda não tiver
make check-os            # confirma macOS em x86_64 ou arm64
make check-dependencies  # lista o que falta, com a URL oficial
make install             # mise + Python 3.12 + uv no seu usuário + uv sync + .env
```

## Instalação manual

Todos os passos seguem a documentação oficial de cada ferramenta. Se algo mudar, a página oficial linkada prevalece.

### 1. Command Line Tools (make, git, curl)

```bash
xcode-select --install
```

### 2. Homebrew

Documentação: <https://brew.sh>

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

### 3. mise, Python 3.12 e uv

Documentação: <https://mise.jdx.dev/getting-started.html>

```bash
curl https://mise.run | sh                                 # ou: brew install mise
echo 'eval "$(~/.local/bin/mise activate zsh)"' >> ~/.zshrc
source ~/.zshrc
cd mba-ia-desafio-esteira-de-acessos
mise trust && mise install      # python 3.12.16 e uv 0.13.10 (do .mise.toml)
uv sync
```

Sem mise, instale o uv pelo instalador oficial (<https://docs.astral.sh/uv/getting-started/installation/>), com `curl -LsSf https://astral.sh/uv/install.sh | sh`, e o Python com `uv python install 3.12`.

### 4. Colima + Docker CLI + Compose + Buildx

Documentação: Colima <https://github.com/abiosoft/colima#installation> · fórmulas [docker](https://formulae.brew.sh/formula/docker), [docker-compose](https://formulae.brew.sh/formula/docker-compose) e [docker-buildx](https://formulae.brew.sh/formula/docker-buildx).

```bash
brew install colima docker docker-compose docker-buildx
```

Registre o Compose e o Buildx como plugins do Docker CLI (instrução que o próprio Homebrew mostra ao instalar), adicionando a `~/.docker/config.json`:

```json
{
  "cliPluginsExtraDirs": ["/opt/homebrew/lib/docker/cli-plugins"]
}
```

Em Macs Intel, o caminho é `/usr/local/lib/docker/cli-plugins` (o mesmo que `$(brew --prefix)/lib/docker/cli-plugins`).

Inicie a VM. Ela usa a arquitetura nativa do Mac por padrão:

```bash
colima start --cpu 4 --memory 6
docker run --rm hello-world
docker compose version
```

Para a VM subir junto com o login: `brew services start colima`.

### 5. Chave do Gemini

Crie a chave em <https://aistudio.google.com/apikey>, depois rode `cp .env.example .env` e preencha `GOOGLE_API_KEY`.

## Observações

- O macOS vem com o bash 3.2. Os scripts em `scripts/` são compatíveis com ele.
- Para verificar portas, os scripts usam `lsof` no macOS e `ss` no Linux.
- Se `make up` reclamar que o daemon não responde, rode `colima status` e `colima start`.

## Conferir

```bash
make check-dependencies
```
