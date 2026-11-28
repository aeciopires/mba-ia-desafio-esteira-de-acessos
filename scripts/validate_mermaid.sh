#!/usr/bin/env bash
# Validates every Mermaid diagram in the Markdown files by rendering it with the
# official mermaid-cli Docker image. Fails on the first file with an invalid diagram.
set -euo pipefail

IMAGE="${MERMAID_IMAGE:-minlag/mermaid-cli:12.0.1}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/.mermaid-out"
mkdir -p "$OUT"

command -v docker >/dev/null 2>&1 || { echo "[ERRO] docker não encontrado: a validação dos diagramas usa a imagem $IMAGE." >&2; exit 1; }

# Portable with the bash 3.2 that ships with macOS (no mapfile).
files=()
while IFS= read -r line; do
  files+=("$line")
done < <(cd "$ROOT" && grep -rl --include='*.md' -E '^```mermaid' . \
  --exclude-dir=.git --exclude-dir=.venv --exclude-dir=var --exclude-dir=.mermaid-out \
  --exclude-dir=dados --exclude-dir=nimbus --exclude-dir=testes | sed 's|^\./||' | sort)

if [[ ${#files[@]} -eq 0 ]]; then
  echo "[OK] Nenhum diagrama Mermaid encontrado."
  exit 0
fi

total=0
for file in "${files[@]}"; do
  count=$(grep -c -E '^```mermaid' "$ROOT/$file")
  total=$((total + count))
  target="$OUT/$(echo "$file" | tr '/' '_')"
  if ! docker run --rm -u "$(id -u):$(id -g)" -v "$ROOT:/src:ro" -v "$OUT:/out" "$IMAGE" \
      -q -i "/src/$file" -o "/out/$(basename "$target")" >"$OUT/last.log" 2>&1; then
    echo "[ERRO] Diagrama Mermaid inválido em $file:" >&2
    sed 's/^/       /' "$OUT/last.log" >&2
    exit 1
  fi
  echo "[OK] $file ($count diagrama(s))"
done
echo "[OK] $total diagrama(s) Mermaid válidos em ${#files[@]} arquivo(s). Imagens em .mermaid-out/"
