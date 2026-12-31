"""Refuse text that looks like a secret. A safety net, not a guarantee."""

from __future__ import annotations

import re

from .search import normalize

# A word that announces a secret whatever follows it
_ALWAYS = re.compile(
    r"\b(password|passwords|passwd|passcode|passphrase|parola d ordine|parola chiave"
    r"|mot de passe|contrasena|kennwort|passwort|chiave (wifi|wi fi|di rete)|api key"
    r"|private key|chiave privata)\b"
    r".*\b(is|e|sono|are|ist|est|es)\b|"
    r"\b(password|passwd|passcode|passphrase|kennwort|passwort)\s*[:=]"
)
# A word that announces a secret when digits are near it
_WITH_DIGITS = re.compile(
    r"\b(pin|puk|cvv|cvc|password|passwd|passcode|codice (dell )?(allarme|antifurto"
    r"|cancello|porta|portone|cassaforte|sicurezza|accesso|sblocco|segreto|wifi)"
    r"|(alarm|door|gate|safe|security|access|unlock|secret) code)\b"
)
_DIGITS = re.compile(r"\d{3,}")
_CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,3})?\b")
_TOKEN = re.compile(
    r"\b(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}"
    r"|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]+)\b"
)


def _luhn(digits: str) -> bool:
    # A row of zeros passes the checksum without being a card
    if len(set(digits)) == 1:
        return False
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char) * (2 if index % 2 else 1)
        total += value - 9 if value > 9 else value
    return total % 10 == 0


def _iban(value: str) -> bool:
    compact = value.replace(" ", "")
    if not 15 <= len(compact) <= 34:
        return False
    rotated = compact[4:] + compact[:4]
    return int("".join(str(int(char, 36)) for char in rotated)) % 97 == 1


def looks_sensitive(text: str) -> bool:
    """Whether a text looks like it holds a password, a code or bank data."""
    if _TOKEN.search(text):
        return True
    if any(_luhn(re.sub(r"\D", "", found)) for found in _CARD.findall(text)):
        return True
    if any(_iban(found.group()) for found in _IBAN.finditer(text.upper())):
        return True
    folded = normalize(text)
    # normalize() drops ':' and '=', so the separators are checked on the raw text
    if _ALWAYS.search(folded) or _ALWAYS.search(text.casefold()):
        return True
    return bool(_WITH_DIGITS.search(folded) and _DIGITS.search(text))
