"""Entry point: `uv run access-pipeline-api` (API on http://localhost:8000 by default)."""

from __future__ import annotations

import argparse
import errno
import socket
import sys

from dotenv import load_dotenv

from access_pipeline.config import ROOT_DIR, get_settings
from access_pipeline.errors import ConfigurationError, PipelineError, PortInUseError
from access_pipeline.version import __version__


def ensure_port_free(host: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError as error:
            if error.errno in (errno.EADDRINUSE, errno.EACCES):
                raise PortInUseError(
                    f"A porta {port} em {host} já está em uso ou não é permitida ({error.strerror}).",
                    hint=(
                        f"Descubra o processo com `ss -ltnp 'sport = :{port}'` (Linux) ou `lsof -i :{port}` (macOS) "
                        "e encerre-o, ou defina outra porta em API_PORT no .env."
                    ),
                ) from error
            raise


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="access-pipeline-api", description="API da esteira de acessos da Nimbus")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--host", help="sobrescreve API_HOST")
    parser.add_argument("--port", type=int, help="sobrescreve API_PORT")
    args = parser.parse_args(argv)

    load_dotenv(ROOT_DIR / ".env", override=False)
    try:
        settings = get_settings()
    except Exception as error:  # noqa: BLE001 - pydantic validation errors from bad env values
        print(f"[E-CONFIG] Configuração inválida: {error}\n  dica: confira os valores do .env (veja .env.example).", file=sys.stderr)
        sys.exit(2)
    host = args.host or settings.api_host
    port = args.port or settings.api_port

    import uvicorn

    from access_pipeline.api.app import check_api_key, create_app

    try:
        check_api_key(settings)
        ensure_port_free(host, port)
    except ConfigurationError as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)

    try:
        app = create_app(settings)
        uvicorn.run(app, host=host, port=port, log_config=None, access_log=False)
    except PipelineError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
