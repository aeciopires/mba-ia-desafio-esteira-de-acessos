"""Corporate e-mail address rule (business rule 3)."""

from __future__ import annotations

import re
import unicodedata

DOMAIN = "nimbus.dev"


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def build_email(full_name: str) -> str:
    """First name + last surname, lowercase, no accents, dot-separated, @nimbus.dev."""
    words = [re.sub(r"[^a-z0-9]", "", _strip_accents(w).lower()) for w in full_name.split()]
    words = [w for w in words if w]
    if len(words) < 2:
        raise ValueError(f"nome completo precisa de nome e sobrenome: {full_name!r}")
    return f"{words[0]}.{words[-1]}@{DOMAIN}"
