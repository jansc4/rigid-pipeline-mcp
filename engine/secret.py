"""
engine/secret.py — hasła wpisane w klocku „Zapytaj”.

W wynikach, Pamięci, historii i zapisie uruchomienia jest tylko znacznik w rodzaju
„••••••‹1a2b3c4d›”. Prawdziwą treść zna wyłącznie pamięć silnika i dostają ją
klocki, których pole ma secret=True, wołając ctx.reveal() w ostatniej chwili.
Hasło znika razem z uruchomieniem, które o nie zapytało, chyba że trzyma je Pamięć
„do wyłączenia silnika” (engine/session.py).
"""

import re
import secrets
from typing import Any

DOTS = "••••••"
MARK = re.compile(DOTS + r"‹[0-9a-f]{8}›")
LOST = f"{DOTS}‹00000000›"         # w zapisie na dysku: tu było coś, co miało zniknąć razem z silnikiem
GONE = "this was kept only until the engine was closed; run the macro from the beginning"
SHORTEST = 4                # krótszego nie szukamy w cudzym tekście, bo zasłaniałoby zwykłe litery i cyfry


class Vault:
    def __init__(self):
        self._known: dict[str, tuple[str, str]] = {}        # znacznik -> (makro z wierzchu, treść)

    def keep(self, macro: str, text: str) -> str:
        mark = f"{DOTS}‹{secrets.token_hex(4)}›"
        self._known[mark] = (macro, text)
        return mark

    def forget(self, macro: str, keep: set[str] = frozenset()) -> None:
        self._known = {k: v for k, v in self._known.items() if v[0] != macro or k in keep}

    def knows(self, value: Any) -> bool:
        """Czy każde hasło w tej wartości da się jeszcze odczytać."""
        return all(mark in self._known for mark in marks(value))

    def dump(self) -> dict:
        return {k: list(v) for k, v in self._known.items()}

    def load(self, known: dict) -> None:
        self._known.update({k: (v[0], v[1]) for k, v in known.items()})

    def reveal(self, text: str) -> str:
        def one(found: re.Match) -> str:
            if found[0] == LOST:
                raise ValueError(GONE)
            if found[0] not in self._known:
                raise ValueError("the password is no longer in memory; run the macro again and it will ask for it")
            return self._known[found[0]][1]
        return MARK.sub(one, text)

    def hide(self, value: Any) -> Any:
        """Zasłania hasło, które wróciło w wyniku albo błędzie, np. gdy wypisała je komenda."""
        return cover(value, [(mark, text) for mark, (_, text) in self._known.items()])


def cover(value: Any, pairs: list[tuple[str, str]]) -> Any:
    """Zamienia każdy tekst z pary (zamiast, tekst) wszędzie, gdzie się pojawia. Najdłuższe najpierw."""
    if not pairs:
        return value
    if isinstance(value, str):
        for instead, text in sorted(pairs, key=lambda p: -len(p[1])):
            if len(text) >= SHORTEST:
                value = value.replace(text, instead)
        return value
    if isinstance(value, list):
        return [cover(v, pairs) for v in value]
    return {k: cover(v, pairs) for k, v in value.items()} if isinstance(value, dict) else value


def marks(value: Any) -> set[str]:
    return set(MARK.findall(value if isinstance(value, str) else repr(value)))


def has_mark(value: Any) -> bool:
    return MARK.search(value if isinstance(value, str) else repr(value)) is not None


def plain(text: str) -> str:
    """Znacznik bez numeru: ten sam przy każdym uruchomieniu."""
    return MARK.sub(DOTS, text)
