#!/usr/bin/env python3
"""Measures latency and extraction accuracy of candidate Gemini models.

Runs the real extractor agent (same instruction, schema and config as the API)
over the evaluator's requests and compares the output with the expected values.
Use it to pick EXTRACTOR_MODEL: one model to develop with, another to validate.

Usage:
    uv run python scripts/measure_models.py --models gemini-2.5-flash gemini-2.5-flash-lite
    uv run python scripts/measure_models.py --list            # models available for the key
    uv run python scripts/measure_models.py --models offline-rules   # smoke test without a key

Each run makes len(CASES) model calls per model: mind the daily quota.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402
from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from access_pipeline.agents.extractor import EXTRACTED_STATE_KEY, build_extractor  # noqa: E402
from access_pipeline.agents.prompts import build_extractor_input, format_catalog  # noqa: E402
from access_pipeline.config import Settings  # noqa: E402
from access_pipeline.errors import describe_model_exception  # noqa: E402

# Directory catalog as served by the MCP server (static copy so this script needs no running services).
TEAMS = [
    {"id": "pagamentos", "nome": "Pagamentos"},
    {"id": "risco", "nome": "Risco"},
    {"id": "plataforma", "nome": "Plataforma"},
    {"id": "dados", "nome": "Dados"},
]
ROLES = [
    {"id": "engenheiro-de-software", "nome": "Engenheiro de software"},
    {"id": "engenheiro-de-dados", "nome": "Engenheiro de dados"},
    {"id": "analista-de-produto", "nome": "Analista de produto"},
]
LEVELS = ["junior", "pleno", "senior"]

CASES = [
    (
        "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03.",
        [],
        {"tipo": "admissao", "pessoa": "Carla Mendes", "time": "risco", "cargo": "engenheiro-de-software", "nivel": "pleno"},
    ),
    (
        "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.",
        [],
        {"tipo": "admissao", "pessoa": "Rodrigo Salles", "time": None, "cargo": "analista-de-produto", "nivel": "pleno"},
    ),
    (
        "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.",
        [{"pergunta": "Qual é o time de Rodrigo Salles?", "resposta": "É do time Jurídico"}],
        {"tipo": "admissao", "pessoa": "Rodrigo Salles", "time": "__not_in_catalog__", "cargo": "analista-de-produto", "nivel": "pleno"},
    ),
    (
        "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.",
        [
            {"pergunta": "Qual é o time de Rodrigo Salles?", "resposta": "É do time Jurídico"},
            {"pergunta": "O time 'Jurídico' não existe. Qual é o time?", "resposta": "É do time de Dados"},
        ],
        {"tipo": "admissao", "pessoa": "Rodrigo Salles", "time": "dados", "cargo": "analista-de-produto", "nivel": "pleno"},
    ),
    (
        "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04.",
        [],
        {"tipo": "admissao", "pessoa": "Beatriz Nunes", "time": "plataforma", "cargo": "engenheiro-de-software", "nivel": "senior"},
    ),
    (
        "Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos.",
        [],
        {"tipo": "admissao", "pessoa": "Renata Duarte", "time": "pagamentos", "cargo": "analista-de-produto", "nivel": "junior"},
    ),
    ("Desligamento do Marcos Vieira, último dia 30/04.", [], {"tipo": "desligamento", "pessoa": "Marcos Vieira"}),
]


def matches(expected: dict, got: dict) -> list[str]:
    wrong = []
    for key, value in expected.items():
        actual = got.get(key)
        if value == "__not_in_catalog__":
            if actual in {t["id"] for t in TEAMS}:
                wrong.append(f"{key}: mapeou para {actual!r} (deveria manter o nome fora do catálogo)")
        elif actual != value:
            wrong.append(f"{key}: esperado {value!r}, veio {actual!r}")
    return wrong


async def run_case(model: str, text: str, dialog: list) -> tuple[dict | None, float, str | None]:
    agent = build_extractor(Settings(EXTRACTOR_MODEL=model))
    runner = InMemoryRunner(agent=agent, app_name="measure")
    session = await runner.session_service.create_session(
        app_name="measure", user_id="u", state={"directory_catalog": format_catalog(TEAMS, ROLES, LEVELS)}
    )
    message = types.Content(role="user", parts=[types.Part(text=build_extractor_input(text, dialog))])
    started = time.perf_counter()
    try:
        async for _ in runner.run_async(user_id="u", session_id=session.id, new_message=message):
            pass
    except Exception as error:  # noqa: BLE001 - report any model failure
        described = describe_model_exception(error, model)
        return None, time.perf_counter() - started, f"[{described.code}] {described.message} {described.hint}"
    elapsed = time.perf_counter() - started
    state = (await runner.session_service.get_session(app_name="measure", user_id="u", session_id=session.id)).state
    return state.get(EXTRACTED_STATE_KEY), elapsed, None


async def measure(model: str) -> dict:
    latencies, failures = [], []
    for index, (text, dialog, expected) in enumerate(CASES, start=1):
        got, elapsed, error = await run_case(model, text, dialog)
        latencies.append(elapsed)
        problems = [error] if error else matches(expected, got or {})
        status = "ok " if not problems else "ERR"
        print(f"  [{status}] caso {index} ({elapsed:5.1f}s) {json.dumps(got, ensure_ascii=False) if got else ''}")
        for problem in problems:
            print(f"        - {problem}")
        if problems:
            failures.append(index)
    return {
        "modelo": model,
        "acertos": f"{len(CASES) - len(failures)}/{len(CASES)}",
        "latencia_p50_s": round(statistics.median(latencies), 2),
        "latencia_max_s": round(max(latencies), 2),
    }


async def measure_all(models: list[str]) -> list[dict]:
    # One event loop for every model: closing a loop per model leaves the genai HTTP clients
    # trying to close their transports on a dead loop ("Event loop is closed").
    summary = []
    for model in models:
        print(f"== {model}")
        summary.append(await measure(model))
    return summary


def list_models() -> None:
    from google import genai

    client = genai.Client()
    for model in client.models.list():
        actions = getattr(model, "supported_actions", None) or []
        if "generateContent" in actions and "gemini" in model.name:
            print(model.name.removeprefix("models/"))


def main() -> int:
    load_dotenv(ROOT / ".env")
    # The ADK logs every failed model call with a full traceback; the summary line per case is enough here.
    logging.getLogger("google_adk").setLevel(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", nargs="*", default=[])
    parser.add_argument("--list", action="store_true", help="lista os modelos Gemini disponíveis para a chave")
    args = parser.parse_args()
    needs_key = any(m != "offline-rules" for m in args.models) or args.list
    if needs_key and not os.environ.get("GOOGLE_API_KEY"):
        print("[E-GEMINI-KEY-MISSING] defina GOOGLE_API_KEY no .env", file=sys.stderr)
        return 2
    if args.list:
        list_models()
        return 0
    if not args.models:
        parser.error("informe --models ou --list")
    summary = asyncio.run(measure_all(args.models))
    print()
    for row in summary:
        print(f"{row['modelo']:<32} acertos {row['acertos']:<6} p50 {row['latencia_p50_s']:>6}s  máx {row['latencia_max_s']:>6}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
