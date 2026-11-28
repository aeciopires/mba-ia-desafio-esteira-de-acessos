#!/usr/bin/env bash
# Checks the software needed to run the project and prints the official
# installation URL of anything missing. It never installs anything by itself.
#   mise, python and uv  -> installed by `make install` (mise, user scope)
#   docker, docker compose, colima (macOS) -> installed through the operating system
set -uo pipefail

missing=0
os="$(uname -s)"
MISE_BIN="$(command -v mise || echo "$HOME/.local/bin/mise")"

ok()   { echo "[OK]    $1"; }
warn() { echo "[AVISO] $1"; }
err()  { echo "[ERRO]  $1" >&2; missing=1; }

# --- mise / python / uv (project scope) ---
if [[ -x "$MISE_BIN" ]]; then
  ok "mise $("$MISE_BIN" --version 2>/dev/null | awk '{print $1}')"
  if "$MISE_BIN" exec -- python --version >/dev/null 2>&1; then
    ok "python $("$MISE_BIN" exec -- python --version 2>&1 | awk '{print $2}') (via mise)"
  else
    err "python do projeto não instalado. Rode: make install"
  fi
  if "$MISE_BIN" exec -- uv --version >/dev/null 2>&1; then
    ok "uv $("$MISE_BIN" exec -- uv --version 2>&1 | awk '{print $2}') (via mise)"
  else
    err "uv do projeto não instalado. Rode: make install"
  fi
else
  err "mise não encontrado. Rode: make install (instala no seu usuário) ou veja https://mise.jdx.dev/getting-started.html"
fi

# --- docker / compose ---
if command -v docker >/dev/null 2>&1; then
  ok "docker $(docker version --format '{{.Client.Version}}' 2>/dev/null || echo '?')"
  if docker compose version >/dev/null 2>&1; then
    ok "docker compose $(docker compose version --short 2>/dev/null)"
  else
    if [[ "$os" == "Darwin" ]]; then
      err "docker compose (plugin v2) não encontrado. Instale: https://formulae.brew.sh/formula/docker-compose (e configure cliPluginsExtraDirs, veja docs/requirements/REQUIREMENTS-macos.md)"
    else
      err "docker compose (plugin v2) não encontrado. Instale: https://docs.docker.com/compose/install/linux/"
    fi
  fi
  if docker info >/dev/null 2>&1; then
    ok "daemon do Docker respondendo"
  else
    if [[ "$os" == "Darwin" ]]; then
      err "o daemon do Docker não responde. Inicie a VM do Colima: colima start (https://github.com/abiosoft/colima)"
    else
      err "o daemon do Docker não responde ou seu usuário não tem permissão. Veja https://docs.docker.com/engine/install/linux-postinstall/"
    fi
  fi
else
  if [[ "$os" == "Darwin" ]]; then
    err "docker (CLI) não encontrado. Instale com Homebrew: https://formulae.brew.sh/formula/docker"
  else
    err "docker não encontrado. Instale o Docker Engine: https://docs.docker.com/engine/install/ubuntu/"
  fi
fi

# --- colima (macOS only) ---
if [[ "$os" == "Darwin" ]]; then
  if command -v colima >/dev/null 2>&1; then
    ok "colima $(colima version 2>/dev/null | head -1 | awk '{print $3}')"
    if colima status >/dev/null 2>&1; then ok "colima em execução"; else err "colima instalado mas parado. Rode: colima start --cpu 4 --memory 6"; fi
  else
    err "colima não encontrado. Instale: https://github.com/abiosoft/colima#installation"
  fi
fi

# --- helpers used by the Makefile ---
for tool in curl git; do
  if command -v "$tool" >/dev/null 2>&1; then ok "$tool"; else err "$tool não encontrado. Instale pelo gerenciador de pacotes do sistema."; fi
done

if [[ -f .env ]]; then
  if grep -qE '^GOOGLE_API_KEY=.+' .env; then
    ok ".env com GOOGLE_API_KEY preenchida"
  else
    warn ".env sem GOOGLE_API_KEY: o agente não conseguirá chamar o Gemini (use EXTRACTOR_MODEL=offline-rules apenas para testes)."
  fi
else
  warn ".env não existe. Rode: make env (e preencha GOOGLE_API_KEY)"
fi

if [[ "$missing" -ne 0 ]]; then
  echo "[ERRO]  Há dependências faltando. Veja REQUIREMENTS.md para a instalação manual." >&2
  exit 1
fi
echo "[OK]    Todas as dependências estão presentes."
