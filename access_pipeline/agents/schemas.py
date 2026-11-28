"""Structured output of the extractor agent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExtractedRequest(BaseModel):
    """What the model read from the HR text. Values are checked later against the directory (MCP)."""

    tipo: Literal["admissao", "desligamento"] | None = Field(
        default=None, description="admissao (hiring) or desligamento (offboarding); null when the text does not say"
    )
    pessoa: str | None = Field(default=None, description="Full name of the person exactly as written; null if absent")
    time: str | None = Field(
        default=None,
        description="Team id from the catalog when it matches; otherwise the team name as mentioned; null if absent",
    )
    cargo: str | None = Field(
        default=None,
        description="Role id from the catalog when it matches; otherwise the role as mentioned; null if absent",
    )
    nivel: str | None = Field(default=None, description="junior, pleno or senior when it matches; otherwise as mentioned; null if absent")
