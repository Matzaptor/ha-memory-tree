"""Word search and the refusal of secrets."""

from __future__ import annotations

import pytest

from custom_components.memory_tree.search import normalize, score
from custom_components.memory_tree.sensitive import looks_sensitive


def test_normalize() -> None:
    """Case, accents and punctuation do not matter."""
    assert normalize("  Perché l'Età,  NO? ") == "perche l eta no"


@pytest.mark.parametrize(
    ("query", "text", "hits"),
    [
        ("plastica", "La plastica passa il martedì", 1),
        ("rifiuto", "Raccolta rifiuti", 1),
        ("allergy", "Allergies: nuts", 1),
        ("martedi", "Passa il martedì", 1),
        ("cat food", "The cat eats dry food", 2),
        ("car", "Carpet cleaning", 1),
        ("is", "isotope", 0),
        ("gatto", "Il cane", 0),
        ("pasta", "pastiglie", 0),
    ],
)
def test_score(query: str, text: str, hits: int) -> None:
    """Words match by their beginning, short ones only when equal."""
    assert score(query, [text]) == hits


@pytest.mark.parametrize(
    "text",
    [
        "The wifi password is sunflower",
        "password: hunter2",
        "La parola d'ordine è girasole",
        "Il codice dell'allarme è 4512",
        "codice cancello 0099",
        "PIN 12345",
        "The door code: 4821",
        "Carta 4111 1111 1111 1111",
        "IBAN IT60 X054 2811 1010 0000 0123 456",
        "key sk-ant-api03-abcdefghijklmnop",
        "La password del wifi e girasole",
    ],
)
def test_secrets_are_refused(text: str) -> None:
    """Passwords, codes and bank data are recognised."""
    assert looks_sensitive(text)


@pytest.mark.parametrize(
    "text",
    [
        "The bins are emptied on Wednesday",
        "Anna was born in 1990",
        "Il codice postale di casa è 20100",
        "Il contatore del gas ha matricola 1234567890123",
        "Call the plumber at 333 1234567",
        "The alarm clock rings at 0700",
        "IT99 XXXX 0000 0000 0000 0000 000",
        "Model AB12 CDEF GHIJ",
    ],
)
def test_ordinary_facts_are_accepted(text: str) -> None:
    """Numbers alone are not secrets."""
    assert not looks_sensitive(text)
