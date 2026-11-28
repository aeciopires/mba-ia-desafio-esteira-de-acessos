"""Business rule 3: corporate e-mail address."""

import pytest

from access_pipeline.policy.email import build_email


@pytest.mark.parametrize(
    ("name", "email"),
    [
        ("Carla Mendes", "carla.mendes@nimbus.dev"),
        ("Rodrigo Salles", "rodrigo.salles@nimbus.dev"),
        ("Otávio Lins", "otavio.lins@nimbus.dev"),
        ("João da Silva Souza", "joao.souza@nimbus.dev"),
        ("  Ângela   Conceição  ", "angela.conceicao@nimbus.dev"),
        ("Ana-Lú D'Ávila", "analu.davila@nimbus.dev"),
    ],
)
def test_build_email(name, email):
    assert build_email(name) == email


def test_single_name_is_rejected():
    with pytest.raises(ValueError):
        build_email("Carla")
