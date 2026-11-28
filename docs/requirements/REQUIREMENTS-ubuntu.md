# Pré-requisitos no Ubuntu (22.04, 24.04, 26.04 · amd64)

<!-- TOC -->

- [Pré-requisitos no Ubuntu (22.04, 24.04, 26.04 · amd64)](#pré-requisitos-no-ubuntu-2204-2404-2604--amd64)
  - [Caminho automático (recomendado)](#caminho-automático-recomendado)
  - [Instalação manual](#instalação-manual)
    - [1. Ferramentas básicas](#1-ferramentas-básicas)
    - [2. mise (gerenciador de versões, no seu usuário)](#2-mise-gerenciador-de-versões-no-seu-usuário)
    - [3. Python 3.12 e uv (via mise, versões do `.mise.toml`)](#3-python-312-e-uv-via-mise-versões-do-misetoml)
    - [4. Docker Engine + plugin Compose](#4-docker-engine--plugin-compose)
    - [5. Chave do Gemini](#5-chave-do-gemini)
  - [Conferir](#conferir)

<!-- TOC -->

## Caminho automático (recomendado)

```bash
make check-os            # confirma Ubuntu 22.04/24.04/26.04 em x86_64
make check-dependencies  # lista o que falta, com a URL oficial
make install             # mise + Python 3.12 + uv no seu usuário + uv sync + .env
```

Se `make` não existir: `sudo apt-get update && sudo apt-get install -y make curl git`.

## Instalação manual

Todos os passos seguem a documentação oficial de cada ferramenta. Se algo mudar, a página oficial linkada prevalece.

### 1. Ferramentas básicas

```bash
sudo apt-get update
sudo apt-get install -y make curl git ca-certificates
```

### 2. mise (gerenciador de versões, no seu usuário)

Documentação: <https://mise.jdx.dev/getting-started.html>

```bash
curl https://mise.run | sh                       # instala em ~/.local/bin/mise
echo 'eval "$(~/.local/bin/mise activate bash)"' >> ~/.bashrc   # zsh: troque bash por zsh e ~/.bashrc por ~/.zshrc
source ~/.bashrc
```

### 3. Python 3.12 e uv (via mise, versões do `.mise.toml`)

```bash
cd mba-ia-desafio-esteira-de-acessos
mise trust && mise install      # python 3.12.16 e uv 0.13.10
uv sync                          # dependências do projeto
```

Sem mise, instale o uv pelo instalador oficial (<https://docs.astral.sh/uv/getting-started/installation/>), com `curl -LsSf https://astral.sh/uv/install.sh | sh`, e o Python com `uv python install 3.12`.

### 4. Docker Engine + plugin Compose

Documentação: <https://docs.docker.com/engine/install/ubuntu/>. Resumo do método por repositório `apt`:

```bash
# remover pacotes conflitantes (se houver)
for pkg in docker.io docker-doc docker-compose docker-compose-v2 podman-docker containerd runc; do sudo apt-get remove -y $pkg; done

# repositório oficial do Docker
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update

# Engine, CLI, Buildx e Compose v2
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Usar o Docker sem `sudo` (<https://docs.docker.com/engine/install/linux-postinstall/>):

```bash
sudo groupadd docker 2>/dev/null || true
sudo usermod -aG docker "$USER"
newgrp docker          # ou saia e entre de novo na sessão
docker run --rm hello-world
docker compose version
```

### 5. Chave do Gemini

Crie a chave em <https://aistudio.google.com/apikey>, depois rode `cp .env.example .env` e preencha `GOOGLE_API_KEY`.

## Conferir

```bash
make check-dependencies
```
