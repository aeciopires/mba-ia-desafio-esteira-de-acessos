"""Error types with stable codes and root-cause hints.

Every error raised by the pipeline carries a `code` (stable, greppable), a
human message and a `hint` that points to the most likely root cause and how to
fix it. Messages shown to operators are in pt-BR because the operators are; the
code itself stays in en-US.
"""

from __future__ import annotations

from typing import Any


class PipelineError(Exception):
    """Base error with a stable code and a root-cause hint."""

    code = "E-PIPELINE"

    def __init__(self, message: str, *, hint: str = "", details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"codigo": self.code, "erro": self.message}
        if self.hint:
            data["dica"] = self.hint
        if self.details:
            data["detalhes"] = self.details
        return data

    def __str__(self) -> str:
        text = f"[{self.code}] {self.message}"
        if self.hint:
            text += f" | dica: {self.hint}"
        return text


class ConfigurationError(PipelineError):
    code = "E-CONFIG"


class MissingApiKeyError(ConfigurationError):
    code = "E-GEMINI-KEY-MISSING"


class PortInUseError(ConfigurationError):
    code = "E-PORT-IN-USE"


class PolicyError(PipelineError):
    code = "E-POLICY"


class DirectoryUnavailableError(PipelineError):
    code = "E-MCP-UNREACHABLE"


class SystemUnavailableError(PipelineError):
    code = "E-NIMBUS-UNREACHABLE"


class RetriesExhaustedError(PipelineError):
    code = "E-SYSTEM-RETRIES-EXHAUSTED"


class UnexpectedSystemResponseError(PipelineError):
    code = "E-SYSTEM-UNEXPECTED-RESPONSE"


class WorkflowError(PipelineError):
    code = "E-WORKFLOW-ERROR"


class ModelError(PipelineError):
    code = "E-GEMINI-ERROR"


class ModelQuotaError(ModelError):
    code = "E-GEMINI-QUOTA"


class RequestNotFoundError(PipelineError):
    code = "E-REQUEST-NOT-FOUND"


class PendingMismatchError(PipelineError):
    code = "E-PENDING-MISMATCH"


def describe_model_exception(error: BaseException, model: str) -> PipelineError:
    """Translate a Gemini/ADK exception into a PipelineError with a useful hint."""
    text = f"{type(error).__name__}: {error}"
    lowered = text.lower()
    if "resource_exhausted" in lowered or "429" in lowered or "quota" in lowered:
        return ModelQuotaError(
            f"Cota do modelo {model} esgotada ou limite de requisições atingido.",
            hint="Aguarde a renovação da cota ou troque EXTRACTOR_MODEL no .env por outro modelo Gemini.",
            details={"causa": text[:500]},
        )
    if "api key" in lowered or "api_key" in lowered or "permission_denied" in lowered or "401" in lowered:
        return MissingApiKeyError(
            "A chave do Google AI Studio foi recusada ou não foi informada.",
            hint="Preencha GOOGLE_API_KEY no .env com uma chave válida do Google AI Studio.",
            details={"causa": text[:500]},
        )
    if "not found" in lowered and "model" in lowered:
        return ModelError(
            f"O modelo {model} não existe ou não está disponível para esta chave.",
            hint="Confira o nome em EXTRACTOR_MODEL e os modelos ativos no Google AI Studio.",
            details={"causa": text[:500]},
        )
    return ModelError(
        f"Falha ao chamar o modelo {model}.",
        hint="Veja o detalhe da causa; se for tempo esgotado, tente outro modelo em EXTRACTOR_MODEL.",
        details={"causa": text[:500]},
    )
