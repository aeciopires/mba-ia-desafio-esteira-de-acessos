#!/usr/bin/env bash
# Checks that the operating system and CPU architecture are supported.
# Supported: Ubuntu 22.04, 24.04, 26.04 (x86_64/amd64) and macOS (x86_64 or arm64).
# Override (at your own risk): SKIP_OS_CHECK=1
set -euo pipefail

SUPPORTED_UBUNTU="22.04 24.04 26.04"
os="$(uname -s)"
arch="$(uname -m)"

fail() {
  echo "[ERRO] $1" >&2
  echo "       Sistemas suportados: Ubuntu ${SUPPORTED_UBUNTU// /, } (amd64) e macOS (amd64 ou arm64)." >&2
  echo "       Veja REQUIREMENTS.md. Para ignorar esta checagem por sua conta e risco: SKIP_OS_CHECK=1" >&2
  if [[ "${SKIP_OS_CHECK:-0}" == "1" ]]; then
    echo "[AVISO] SKIP_OS_CHECK=1: seguindo mesmo assim." >&2
    exit 0
  fi
  exit 1
}

case "$os" in
  Linux)
    [[ -r /etc/os-release ]] || fail "não encontrei /etc/os-release para identificar a distribuição Linux."
    # shellcheck disable=SC1091
    . /etc/os-release
    [[ "${ID:-}" == "ubuntu" ]] || fail "distribuição Linux não suportada: ${PRETTY_NAME:-${ID:-desconhecida}}."
    [[ " $SUPPORTED_UBUNTU " == *" ${VERSION_ID:-} "* ]] || fail "Ubuntu ${VERSION_ID:-?} não suportado."
    [[ "$arch" == "x86_64" ]] || fail "arquitetura $arch não suportada no Ubuntu (use amd64/x86_64)."
    echo "[OK] Sistema suportado: Ubuntu ${VERSION_ID} (${arch}) -> veja docs/requirements/REQUIREMENTS-ubuntu.md"
    ;;
  Darwin)
    [[ "$arch" == "x86_64" || "$arch" == "arm64" ]] || fail "arquitetura $arch não suportada no macOS."
    echo "[OK] Sistema suportado: macOS $(sw_vers -productVersion 2>/dev/null || echo '?') (${arch}) -> veja docs/requirements/REQUIREMENTS-macos.md"
    ;;
  *)
    fail "sistema operacional não suportado: $os."
    ;;
esac
