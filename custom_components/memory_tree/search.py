"""Word matching that ignores case, accents and most word endings."""

from __future__ import annotations

from collections.abc import Iterable
import re
import unicodedata

_WORD = re.compile(r"\w+")
# Shortest beginning of a word that counts as a match
_MIN_STEM = 3


def normalize(text: str) -> str:
    """Fold case and accents and collapse spaces and punctuation."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(_WORD.findall(plain))


def _matches(query: str, word: str) -> bool:
    if query == word:
        return True
    shortest = min(len(query), len(word))
    if shortest < _MIN_STEM:
        return False
    if query.startswith(word) or word.startswith(query):
        return True
    # Same word with another ending, such as a plural: all but the last letter
    stem = max(4, shortest - 1)
    return (
        abs(len(query) - len(word)) <= 2
        and shortest >= stem
        and query[:stem] == word[:stem]
    )


def score(query: str, texts: Iterable[str]) -> int:
    """Return how many words of the query appear in the texts."""
    words = {word for text in texts for word in normalize(text).split()}
    return sum(
        any(_matches(term, word) for word in words)
        for term in set(normalize(query).split())
    )
