"""The only LLM agent: reads the HR text and fills ExtractedRequest.

It has no tools and no say over accesses. The directory catalog it sees comes
from the MCP server (loaded by a code node into session state), and every value
it returns is checked against the directory again, in code, by the
`validate_request` node.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.genai import types

from access_pipeline.agents.offline_model import OfflineRulesLlm
from access_pipeline.agents.prompts import EXTRACTOR_INSTRUCTION
from access_pipeline.agents.schemas import ExtractedRequest
from access_pipeline.config import Settings

EXTRACTOR_NAME = "extractor"
EXTRACTED_STATE_KEY = "extracted"


def build_extractor(settings: Settings) -> LlmAgent:
    model = OfflineRulesLlm() if settings.offline_model else settings.extractor_model
    return LlmAgent(
        name=EXTRACTOR_NAME,
        model=model,
        description="Turns a free-text HR request into a structured request.",
        instruction=EXTRACTOR_INSTRUCTION,
        output_schema=ExtractedRequest,
        output_key=EXTRACTED_STATE_KEY,
        include_contents="none",
        generate_content_config=types.GenerateContentConfig(temperature=0),
    )
