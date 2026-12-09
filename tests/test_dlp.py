from __future__ import annotations

import pytest

from iara import dlp


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("CPF 529.982.247-25", "CPF [CPF]"),
        ("CPF 52998224725.", "CPF [CPF]."),
        ("ligue (11) 95555-0101", "ligue [TELEFONE]"),
        ("ligue (11)95555-0101", "ligue [TELEFONE]"),
        ("ligue 11 95555-0101", "ligue [TELEFONE]"),
        ("ligue 95555 0101", "ligue [TELEFONE]"),
        ("fixo 3333-4444", "fixo [TELEFONE]"),
        ("placa ABC1D23", "placa [PLACA]"),
        ("placa ABC-1234", "placa [PLACA]"),
    ],
)
def test_masks_brazilian_personal_data(raw: str, masked: str) -> None:
    assert dlp.mask(raw) == masked


@pytest.mark.parametrize(
    "text",
    [
        "apólice AUTO-7781",
        "franquia de R$ 2.500,00 e limite de R$ 10.000,00",
        "protocolo SIN-000001",
        "em 08/12/2026, às 14:30",
        "CEP 01310-100",
        "cláusula 3.1, 7 dias, 15 dias",
    ],
)
def test_leaves_business_data_alone(text: str) -> None:
    assert dlp.mask(text) == text


def test_cpf_digits_are_never_read_as_a_phone() -> None:
    assert dlp.mask("52998224725") == "[CPF]"


def test_known_limit_any_eight_digit_number_looks_like_a_phone() -> None:
    """Documents a false positive the course shows on purpose: regex has no context."""
    assert dlp.mask("pedido 20261208") == "pedido [TELEFONE]"


def test_known_limit_a_four_digit_protocol_looks_like_an_old_plate() -> None:
    """Why claim protocols have six digits: SIN-0001 has the shape of an old plate (ABC-1234)."""
    assert dlp.mask("protocolo SIN-0001") == "protocolo [PLACA]"


def test_known_limit_names_and_addresses_are_not_detected() -> None:
    assert dlp.mask("Marina Teixeira, Rua das Acácias, 120") == "Marina Teixeira, Rua das Acácias, 120"


def test_find_lists_labels_once_in_pattern_order() -> None:
    assert dlp.find("ABC1D23 529.982.247-25 529.982.247-25") == ["CPF", "PLACA"]
