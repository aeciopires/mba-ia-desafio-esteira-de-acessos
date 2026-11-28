"""Directory checks in code: missing or unknown data becomes a question, never a guess."""

from access_pipeline.workflow.validation import validate_extracted


async def test_complete_admission(fake_directory):
    result = await validate_extracted(
        {"tipo": "admissao", "pessoa": "Carla Mendes", "time": "Risco", "cargo": "engenheira de software", "nivel": "plena"}, fake_directory
    )
    assert result.request == {
        "tipo": "admissao",
        "pessoa": "Carla Mendes",
        "email": "carla.mendes@nimbus.dev",
        "time": "risco",
        "cargo": "engenheiro-de-software",
        "nivel": "pleno",
        "gestor": {"id": "g2", "nome": "Otávio Lins", "email": "otavio.lins@nimbus.dev"},
    }
    assert ("consultar_time", "Risco") in fake_directory.calls


async def test_missing_team_asks(fake_directory):
    result = await validate_extracted(
        {"tipo": "admissao", "pessoa": "Rodrigo Salles", "cargo": "analista-de-produto", "nivel": "pleno"}, fake_directory
    )
    assert result.request is None and result.problems == ["time_ausente"]
    assert "Rodrigo Salles" in result.question


async def test_unknown_team_asks_again(fake_directory):
    result = await validate_extracted(
        {"tipo": "admissao", "pessoa": "Rodrigo Salles", "time": "Jurídico", "cargo": "analista-de-produto", "nivel": "pleno"},
        fake_directory,
    )
    assert result.problems == ["time_inexistente"] and "Jurídico" in result.question


async def test_unknown_role_and_level(fake_directory):
    result = await validate_extracted(
        {"tipo": "admissao", "pessoa": "Ana Souza", "time": "dados", "cargo": "designer", "nivel": "estagiaria"}, fake_directory
    )
    assert result.problems == ["cargo_inexistente", "nivel_inexistente"]


async def test_missing_type_and_name(fake_directory):
    assert (await validate_extracted({}, fake_directory)).problems == ["tipo_ausente"]
    assert (await validate_extracted({"tipo": "admissao"}, fake_directory)).problems == ["pessoa_ausente"]
    assert (await validate_extracted({"tipo": "admissao", "pessoa": "Ana"}, fake_directory)).problems == ["pessoa_incompleta"]


async def test_offboarding_uses_directory_email(fake_directory):
    result = await validate_extracted({"tipo": "desligamento", "pessoa": "Marcos Vieira"}, fake_directory)
    assert result.request["email"] == "marcos.vieira@nimbus.dev"
    unknown = await validate_extracted({"tipo": "desligamento", "pessoa": "Fulano de Tal"}, fake_directory)
    assert unknown.problems == ["pessoa_inexistente"]
