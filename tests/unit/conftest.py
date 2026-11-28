from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from fakes import FakeDirectory, FakeSystems  # noqa: E402

from access_pipeline.policy.engine import load_policy  # noqa: E402
from access_pipeline.systems.http import RetryPolicy, SystemsTransport  # noqa: E402
from access_pipeline.systems.provisioning import SystemClients  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def policy() -> dict:
    return load_policy(ROOT / "dados" / "politica.json")


@pytest.fixture
def fake_systems() -> FakeSystems:
    return FakeSystems()


@pytest.fixture
def fake_directory() -> FakeDirectory:
    return FakeDirectory()


@pytest.fixture
def retry() -> RetryPolicy:
    return RetryPolicy(max_attempts=6, base_delay_s=0, max_delay_s=0)


@pytest.fixture
async def clients(fake_systems: FakeSystems):
    client = httpx.AsyncClient(base_url="http://nimbus.test", transport=fake_systems.transport())
    transport = SystemsTransport("http://nimbus.test", client=client)
    yield SystemClients.build(transport)
    await client.aclose()
