"""
engine/secret.py — hasła wpisane w klocku „Zapytaj”.

W wynikach, Pamięci, historii i zapisie uruchomienia jest tylko znacznik w rodzaju
„••••••‹1a2b3c4d›”. Prawdziwą treść zna wyłącznie pamięć silnika i dostają ją
klocki, których pole ma secret=True, wołając ctx.reveal() w ostatniej chwili.
Hasło znika razem z uruchomieniem, które o nie zapytało, albo z silnikiem.
"""

import re
import secrets
from typing import Any

DOTS = "••••••"
MARK = re.compile(DOTS + r"‹[0-9a-f]{8}›")
SHORTEST = 4                # krótszego nie szukamy w cudzym tekście, bo zasłaniałoby zwykłe litery i cyfry


class Vault:
    def __init__(self):
        self._known: dict[str, tuple[str, str]] = {}        # znacznik -> (makro z wierzchu, treść)

    def keep(self, macro: str, text: str) -> str:
        mark = f"{DOTS}‹{secrets.token_hex(4)}›"
        self._known[mark] = (macro, text)
        return mark

    def forget(self, macro: str) -> None:
        self._known = {k: v for k, v in self._known.items() if v[0] != macro}

    def reveal(self, text: str) -> str:
        def one(found: re.Match) -> str:
            if found[0] not in self._known:
                raise ValueError("the password is no longer in memory; run the macro again and it will ask for it")
            return self._known[found[0]][1]
        return MARK.sub(one, text)

    def hide(self, value: Any) -> Any:
        """Zasłania hasło, które wróciło w wyniku albo błędzie, np. gdy wypisała je komenda."""
        if not self._known:
            return value
        if isinstance(value, str):
            for mark, (_, text) in sorted(self._known.items(), key=lambda kv: -len(kv[1][1])):
                if len(text) >= SHORTEST:
                    value = value.replace(text, mark)
            return value
        if isinstance(value, list):
            return [self.hide(v) for v in value]
        return {k: self.hide(v) for k, v in value.items()} if isinstance(value, dict) else value


def has_mark(value: Any) -> bool:
    return MARK.search(value if isinstance(value, str) else repr(value)) is not None


def plain(text: str) -> str:
    """Znacznik bez numeru: ten sam przy każdym uruchomieniu."""
    return MARK.sub(DOTS, text)
