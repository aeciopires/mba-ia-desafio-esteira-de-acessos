#!/usr/bin/env bash
# Checks that the ports used by the stack are free. Each argument is NAME=PORT.
# On conflict, prints the process holding the port and the variable to change.
set -uo pipefail

busy=0
os="$(uname -s)"

holder() {
  local port="$1"
  if [[ "$os" == "Darwin" ]]; then
    lsof -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null | awk 'NR>1 {print $1" (pid "$2")"}' | sort -u | paste -sd, -
  else
    ss -ltnpH "sport = :$port" 2>/dev/null | grep -oE 'users:\(\("[^"]+",pid=[0-9]+' | sed -E 's/users:\(\("([^"]+)",pid=([0-9]+)/\1 (pid \2)/' | sort -u | paste -sd, -
  fi
}

in_use() {
  local port="$1"
  if [[ "$os" == "Darwin" ]]; then
    lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
  else
    [[ -n "$(ss -ltnH "sport = :$port" 2>/dev/null)" ]]
  fi
}

for pair in "$@"; do
  name="${pair%%=*}"
  port="${pair##*=}"
  if in_use "$port"; then
    who="$(holder "$port")"
    echo "[ERRO] Porta $port ($name) já está em uso${who:+ por $who}." >&2
    echo "       Encerre o processo ou defina outra porta: $name=<porta livre> no .env (veja docs/configuracao.md)." >&2
    busy=1
  fi
done

if [[ "$busy" -ne 0 ]]; then
  exit 1
fi
echo "[OK] Portas livres: $*"
