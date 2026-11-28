"""Prompts for the extractor agent.

The instruction uses ADK state templating: `{directory_catalog}` is filled from
session state with the teams, roles and levels fetched from the MCP directory.
No literal braces may appear in the text besides that placeholder.
"""

EXTRACTOR_INSTRUCTION = """You read access requests written in Brazilian Portuguese by the HR team of the company Nimbus
and turn them into a structured request. You only extract what is written. You never decide accesses.

Valid values from the company directory:
{directory_catalog}

Rules:
- tipo: "admissao" for a hiring (admissão, contratação, entrada) and "desligamento" for an offboarding
  (desligamento, demissão, saída, último dia). Null when the text does not say.
- pessoa: the person's full name exactly as written, without titles. Null if absent.
- time: the team id from the catalog when the text mentions one of the catalog teams (match by name or id,
  ignoring case and accents). If the text mentions a team that is NOT in the catalog, return the team
  name exactly as mentioned (do not map it to another team). Null if no team is mentioned.
- cargo: the role id from the catalog. Feminine or masculine forms are the same role
  (engenheira de software = engenheiro-de-software). If the role is not in the catalog, return it as mentioned.
  Null if absent.
- nivel: junior, pleno or senior. Feminine forms are the same level (plena = pleno, júnior = junior,
  sênior = senior). Null if absent.
- Dates, start days and other details are irrelevant: ignore them.
- Never invent a value. When the information is missing, return null.
- The input may contain previous questions to HR and HR's answers. Answers complete or correct the
  original request; the most recent answer wins.
- For an offboarding (desligamento), time, cargo and nivel are not needed: return them as null.

Reply only with the JSON object of the schema."""


def build_extractor_input(request_text: str, dialog: list[dict[str, str]]) -> str:
    """Text the agent receives: the original request plus every HR question and answer so far."""
    lines = [f"Pedido do RH: {request_text.strip()}"]
    if dialog:
        lines.append("")
        lines.append("Perguntas feitas ao RH e respostas recebidas, em ordem:")
        for turn in dialog:
            lines.append(f"- Pergunta: {turn['pergunta']}")
            lines.append(f"  Resposta do RH: {turn['resposta']}")
    return "\n".join(lines)


def format_catalog(teams: list[dict], roles: list[dict], levels: list[str]) -> str:
    team_lines = "; ".join(f"{t['id']} ({t['nome']})" for t in teams)
    role_lines = "; ".join(f"{r['id']} ({r['nome']})" for r in roles)
    return f"Teams: {team_lines}\nRoles: {role_lines}\nLevels: {', '.join(levels)}"
