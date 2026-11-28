"""Fixtures for the end-to-end tests that replay the evaluator flow.

Needs the Nimbus services running (`uv run nimbus-sistemas`, `uv run nimbus-diretorio`
or `make up`). The API is used at API_URL when it is already up; otherwise the
tests start it themselves with `uv run access-pipeline-api`. Step 7 restarts the
API: with API_RESTART_CMD set (e.g. `docker compose restart api`) that command is
used; otherwise the API process started by the tests is stopped and started again.
"""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
API_URL = os.environ.get("API_URL", f"http://localhost:{os.environ.get('API_PORT', '8000')}")
SYSTEMS_URL = os.environ.get("NIMBUS_SISTEMAS_URL", "http://localhost:8100")
API_TIMEOUT_S = float(os.environ.get("API_TIMEOUT_S", "600"))


def _up(url: str) -> bool:
    try:
        return httpx.get(f"{url}/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


def _wait_up(url: str, timeout: float = 60) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _up(url):
            return
        time.sleep(0.5)
    raise RuntimeError(f"[E-TEST] API não respondeu em {url}/health após {timeout}s. Veja var/test-api.log.")


class ApiController:
    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.restart_cmd = os.environ.get("API_RESTART_CMD")

    def start(self) -> None:
        if _up(API_URL):
            return
        log = open(ROOT / "var" / "test-api.log", "ab")  # noqa: SIM115 - kept open for the child process
        self.process = subprocess.Popen(["uv", "run", "access-pipeline-api"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        _wait_up(API_URL)

    def stop(self) -> None:
        if self.process is not None:
            self.process.send_signal(signal.SIGINT)  # same as Ctrl+C
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.process = None

    def restart(self) -> None:
        if self.restart_cmd:
            subprocess.run(shlex.split(self.restart_cmd), cwd=ROOT, check=True)
            time.sleep(1)
            _wait_up(API_URL, timeout=120)
            return
        if self.process is None:
            pytest.skip("API externa sem API_RESTART_CMD: não é possível reiniciar a API neste modo.")
        self.stop()
        self.start()


@pytest.fixture(scope="session")
def systems() -> Iterator[httpx.Client]:
    try:
        httpx.get(f"{SYSTEMS_URL}/admin/falhas", timeout=3).raise_for_status()
    except httpx.HTTPError as error:
        pytest.exit(f"[E-TEST] Sistemas da Nimbus fora do ar em {SYSTEMS_URL} ({error}). Rode `make up` ou `uv run nimbus-sistemas`.", 2)
    with httpx.Client(base_url=SYSTEMS_URL, timeout=30) as client:
        yield client


@pytest.fixture(scope="session")
def api_controller() -> Iterator[ApiController]:
    (ROOT / "var").mkdir(exist_ok=True)
    controller = ApiController()
    controller.start()
    yield controller
    controller.stop()


@pytest.fixture(scope="session")
def api(api_controller: ApiController) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=API_URL, timeout=API_TIMEOUT_S) as client:
        yield client


@pytest.fixture(scope="session")
def shared() -> dict:
    """Ids shared between the ordered steps of the flow."""
    return {}
