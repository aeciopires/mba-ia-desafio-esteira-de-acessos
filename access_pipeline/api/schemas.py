"""Pydantic models of the API contract (also used to build the OpenAPI/Swagger docs)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EXAMPLE_TEXTS = {
    "completo": "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03.",
    "sem_time": "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.",
    "sensivel": "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04.",
    "desligamento": "Desligamento do Marcos Vieira, último dia 30/04.",
}


class OpenRequest(BaseModel):
    texto: str = Field(min_length=1, description="Pedido do RH em texto livre, em português.")

    model_config = ConfigDict(json_schema_extra={"examples": [{"texto": t} for t in EXAMPLE_TEXTS.values()]})


class AnswerRequest(BaseModel):
    pendencia_id: str = Field(min_length=1, description="Id da pendência aberta, devolvido em `pendencia.id`.")
    resposta: dict[str, Any] = Field(
        description='Para `dado_faltante`: `{"texto": "..."}`. Para `aprovacao`: `{"aprovado": true}` ou `{"aprovado": false}`.'
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"pendencia_id": "rh-1a2b3c4d-1", "resposta": {"texto": "É do time de Dados"}},
                {"pendencia_id": "aprovacao-1a2b3c4d", "resposta": {"aprovado": True}},
            ]
        }
    )


class Pending(BaseModel):
    id: str
    tipo: Literal["dado_faltante", "aprovacao"]
    mensagem: str
    gestor: dict[str, Any] | None = Field(default=None, description="Gestor responsável (somente em aprovacao).")
    acessos_sensiveis: list[str] | None = Field(default=None, description="Acessos sensíveis aguardando decisão (somente em aprovacao).")
    time: str | None = None
    problemas: list[str] | None = Field(
        default=None, description="Dados que faltam ou não existem no diretório (somente em dado_faltante)."
    )

    model_config = ConfigDict(extra="allow")


class Accesses(BaseModel):
    criados: list[str] = Field(default_factory=list, description="Itens no formato sistema:recurso.")
    revogados: list[str] = Field(default_factory=list, description="Itens no formato sistema:recurso.")


class RequestView(BaseModel):
    pedido_id: str
    situacao: Literal["aguardando_resposta", "concluido", "falhou"]
    pendencia: Pending | None
    pedido: dict[str, Any] | None
    acessos: Accesses

    model_config = ConfigDict(
        extra="allow",
        json_schema_extra={
            "examples": [
                {
                    "pedido_id": "4f8a3c1e-0000-4000-8000-000000000000",
                    "situacao": "concluido",
                    "pendencia": None,
                    "pedido": {
                        "tipo": "admissao",
                        "pessoa": "Carla Mendes",
                        "time": "risco",
                        "cargo": "engenheiro-de-software",
                        "nivel": "pleno",
                    },
                    "acessos": {"criados": ["email:carla.mendes@nimbus.dev", "github:risco"], "revogados": []},
                }
            ]
        },
    )


class TrailItem(BaseModel):
    horario: str
    etapa: str
    detalhe: Any


class ErrorBody(BaseModel):
    codigo: str
    erro: str
    dica: str | None = None
    detalhes: dict[str, Any] | None = None


class Health(BaseModel):
    status: str
    versao: str
    dependencias: dict[str, Any] = Field(default_factory=dict)
