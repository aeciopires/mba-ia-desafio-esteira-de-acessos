#!/usr/bin/env python3
"""Tiny TCP forwarder that exposes loopback-only services outside their container.

The Nimbus simulators bind to 127.0.0.1 (fixed in code we must not change), so
Docker's published ports cannot reach them. This process shares their network
namespace, listens on the container's own interface address and forwards each
connection to 127.0.0.1 on the same port. Binding to the interface address (not
0.0.0.0) avoids clashing with the services already bound to 127.0.0.1.

Usage: forward.py PORT [PORT ...]
"""

from __future__ import annotations

import asyncio
import socket
import sys


def interface_address() -> str:
    address = socket.gethostbyname(socket.gethostname())
    if address.startswith("127."):
        print("[E-GATEWAY] não encontrei o IP da interface do container; confira network_mode no docker-compose.yml", file=sys.stderr)
        sys.exit(1)
    return address


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        writer.close()


def handler(port: int):
    async def handle(client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter) -> None:
        try:
            upstream_reader, upstream_writer = await asyncio.open_connection("127.0.0.1", port)
        except OSError as error:
            print(f"[E-GATEWAY] 127.0.0.1:{port} recusou a conexão ({error}); o serviço da Nimbus já subiu?", file=sys.stderr)
            client_writer.close()
            return
        await asyncio.gather(pipe(client_reader, upstream_writer), pipe(upstream_reader, client_writer))

    return handle


async def main(ports: list[int]) -> None:
    address = interface_address()
    servers = [await asyncio.start_server(handler(p), address, p) for p in ports]
    print(f"gateway: {address}:{ports} -> 127.0.0.1", flush=True)
    await asyncio.gather(*(s.serve_forever() for s in servers))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    asyncio.run(main([int(p) for p in sys.argv[1:]]))
