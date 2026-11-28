"""The offline model (tests only) must read the evaluator's requests correctly."""

import json

import pytest
from fakes import LEVELS, ROLES, TEAMS
from google.adk.models.llm_request import LlmRequest
from google.genai import types

from access_pipeline.agents.offline_model import OfflineRulesLlm
from access_pipeline.agents.prompts import EXTRACTOR_INSTRUCTION, build_extractor_input, format_catalog


async def extract(text: str, dialog=None) -> dict:
    instruction = EXTRACTOR_INSTRUCTION.replace("{directory_catalog}", format_catalog(TEAMS, ROLES, LEVELS))
    request = LlmRequest(
        contents=[types.Content(role="user", parts=[types.Part(text=build_extractor_input(text, dialog or []))])],
        config=types.GenerateContentConfig(system_instruction=instruction),
    )
    responses = [r async for r in OfflineRulesLlm().generate_content_async(request)]
    return json.loads(responses[0].content.parts[0].text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03.",
            {"tipo": "admissao", "pessoa": "Carla Mendes", "time": "risco", "cargo": "engenheiro-de-software", "nivel": "pleno"},
        ),
        (
            "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.",
            {"tipo": "admissao", "pessoa": "Rodrigo Salles", "time": None, "cargo": "analista-de-produto", "nivel": "pleno"},
        ),
        (
            "Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos.",
            {"tipo": "admissao", "pessoa": "Renata Duarte", "time": "pagamentos", "cargo": "analista-de-produto", "nivel": "junior"},
        ),
        (
            "Desligamento do Marcos Vieira, último dia 30/04.",
            {"tipo": "desligamento", "pessoa": "Marcos Vieira", "time": None, "cargo": None, "nivel": None},
        ),
    ],
)
async def test_evaluator_texts(text, expected):
    assert await extract(text) == expected


async def test_dialog_answers_complete_the_request():
    text = "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem."
    juridico = await extract(text, [{"pergunta": "Qual é o time?", "resposta": "É do time Jurídico"}])
    assert juridico["time"] == "Jurídico"
    dados = await extract(
        text, [{"pergunta": "Qual é o time?", "resposta": "É do time Jurídico"}, {"pergunta": "Qual?", "resposta": "É do time de Dados"}]
    )
    assert dados["time"] == "dados"
